import asyncio
import json
from collections.abc import AsyncIterator, Callable
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx2
import pytest
from docling_core.types.doc import (
    BoundingBox,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)
from fastapi import FastAPI, UploadFile
from openai import AsyncOpenAI
from PIL import Image
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import ConfigurationError, get_settings
from api.db import get_engine, get_session
from api.models import (
    Concept,
    Source,
    SourceImage,
    SourcePart,
    SourceReference,
    Subject,
    Theme,
)
from api.models.source import TextBox
from api.models.types import EMBEDDING_DIMENSIONS, Box
from api.services import conversion, embeddings, originals, sources
from api.services.conversion import (
    ConversionError,
    ConvertedPage,
    ConvertedPicture,
    PageState,
    build_text,
    convert,
)
from api.services.sources import (
    SourceNotFoundError,
    delete_source,
    ensure_parts,
    store_file,
    store_upload,
)
from api.views.sources import router

pytestmark = pytest.mark.anyio

PDF = b"%PDF-1.7 content"
BOX = Box(left=0.1, top=0.1, right=0.9, bottom=0.2)
PAGES = [
    ConvertedPage(
        page_number=1,
        text="## Sum",
        text_boxes=[TextBox(start=0, end=6, box=BOX)],
        image="1.jpg",
        pictures=[ConvertedPicture(image="1-1.jpg", box=BOX, caption="Two apples")],
    ),
    ConvertedPage(page_number=2, text="", text_boxes=[], image="2.jpg", pictures=[]),
]


@pytest.fixture(autouse=True)
def storage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    return tmp_path


@pytest.fixture
async def http(session: AsyncSession) -> AsyncIterator[httpx2.AsyncClient]:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_session] = lambda: session
    transport = httpx2.ASGITransport(app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture
async def saved_source(database: None) -> AsyncIterator[int]:
    """A committed source, because the conversion opens its own sessions."""
    engine = get_engine()
    async with AsyncSession(engine, expire_on_commit=False) as session:
        source = await store_upload(session, "book.pdf", UploadFile(BytesIO(PDF)))
        assert source.id
        yield source.id
        await session.exec(delete(Source).where(col(Source.id) == source.id))
        await session.commit()
    await engine.dispose()


def files(folder: Path) -> list[str]:
    return sorted(
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*")
        if path.is_file()
    )


@pytest.mark.parametrize(
    ("content", "kind", "media_type", "extension"),
    [
        (PDF, "document", "application/pdf", "pdf"),
        (b"\x89PNG\r\n\x1a\n...", "image", "image/png", "png"),
        (b"\xff\xd8\xff\xe0...", "image", "image/jpeg", "jpg"),
        (b"RIFF\x04\x00\x00\x00WEBPVP8 ", "image", "image/webp", "webp"),
    ],
)
async def test_upload_and_list(
    http: httpx2.AsyncClient,
    storage: Path,
    content: bytes,
    kind: str,
    media_type: str,
    extension: str,
) -> None:
    upload = {"file": ("My book.txt", content, "text/plain")}
    response = await http.post("/sources", files=upload)
    assert response.status_code == 201
    body = response.json()
    assert body == {
        "id": body["id"],
        "title": "My book",
        "kind": kind,
        "media_type": media_type,
    }
    [path] = files(storage)
    assert path.startswith("sources/") and path.endswith(f"/original.{extension}")
    assert (storage / path).read_bytes() == content

    upload = {"file": ("Copy.pdf", content, "application/pdf")}
    assert (await http.post("/sources", files=upload)).json() == body
    assert files(storage) == [path]
    [listed] = (await http.get("/sources")).json()
    assert listed == {**body, "pages": 0, "subject_ids": []}


async def test_new_title_stays_after_the_same_upload(http: httpx2.AsyncClient) -> None:
    upload = {"file": ("book.pdf", PDF, "application/pdf")}
    source = (await http.post("/sources", files=upload)).json()
    path = f"/sources/{source['id']}"
    renamed = await http.patch(path, json={"title": "  Algebra notes "})
    assert renamed.json() == {**source, "title": "Algebra notes"}
    assert (await http.post("/sources", files=upload)).json() == renamed.json()
    for title in ("", "  ", "x" * 201):
        assert (await http.patch(path, json={"title": title})).status_code == 422
    assert (await http.patch("/sources/0", json={"title": "A"})).status_code == 404


@pytest.mark.parametrize("content", [b"", b"# Text", b"RIFF\x04\x00\x00\x00WAVE"])
async def test_unsupported_file_is_refused(
    http: httpx2.AsyncClient, storage: Path, content: bytes
) -> None:
    upload = {"file": ("book.pdf", content, "application/pdf")}
    assert (await http.post("/sources", files=upload)).status_code == 415
    assert files(storage) == []


async def test_large_file_is_refused(
    http: httpx2.AsyncClient, storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sources, "MAX_FILE_SIZE", len(PDF))
    monkeypatch.setattr(sources, "CHUNK_SIZE", 8)
    upload = {"file": ("book.pdf", PDF + b".", "application/pdf")}
    assert (await http.post("/sources", files=upload)).status_code == 413
    assert files(storage) == []
    assert (await http.post("/sources", files={"file": PDF})).status_code == 201


async def test_large_request_is_not_read(http: httpx2.AsyncClient) -> None:
    async def body() -> AsyncIterator[bytes]:
        yield b'--x\r\nContent-Disposition: form-data; name="file"; '
        yield b'filename="book.pdf"\r\n\r\n%PDF-'
        while True:
            yield bytes(1024 * 1024)

    headers = {"Content-Type": "multipart/form-data; boundary=x"}
    for content in (body(), b"."):
        size = {} if content != b"." else {"Content-Length": str(10**9)}
        response = await http.post("/sources", content=content, headers=headers | size)
        assert response.status_code == 413


async def test_failed_commit_leaves_no_file(
    session: AsyncSession, storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail() -> None:
        raise RuntimeError("No connection")

    book = storage / "book.pdf"
    book.write_bytes(PDF)
    with monkeypatch.context() as patch:
        patch.setattr(session, "commit", fail)
        with pytest.raises(RuntimeError):
            await store_file(session, book)
    assert files(storage) == ["book.pdf"]


async def test_upload_restores_missing_file(
    session: AsyncSession, storage: Path
) -> None:
    book = storage / "book.pdf"
    book.write_bytes(PDF)
    source = await store_file(session, book)
    (storage / source.file_path).unlink()
    assert await store_file(session, book) == source
    assert (storage / source.file_path).read_bytes() == PDF


async def test_delete(
    http: httpx2.AsyncClient, session: AsyncSession, storage: Path
) -> None:
    source = await store_upload(session, "book.pdf", UploadFile(BytesIO(PDF)))
    subject = Subject(title="Mathematics")
    session.add(subject)
    await session.flush()
    assert source.id and subject.id
    theme = Theme(subject_id=subject.id, title="Theme")
    part = SourcePart(
        source_id=source.id,
        page_number=1,
        text="One",
        image_path="1.jpg",
        text_boxes=[],
    )
    session.add_all([theme, part])
    await session.flush()
    assert theme.id
    concept = Concept(theme_id=theme.id, title="Sum", description="Text")
    session.add(concept)
    await session.flush()
    reference = SourceReference(
        concept_id=concept.id, source_part_id=part.id, start=0, length=3
    )
    session.add(reference)
    await session.flush()

    assert (await http.delete(f"/sources/{source.id}")).status_code == 409
    assert files(storage) == [source.file_path]
    await session.delete(reference)
    await session.flush()
    assert (await http.delete(f"/sources/{source.id}")).status_code == 204
    assert files(storage) == []
    assert (await http.delete(f"/sources/{source.id}")).status_code == 404


async def test_failed_file_deletion_is_only_logged(
    session: AsyncSession, storage: Path, caplog: pytest.LogCaptureFixture
) -> None:
    source = await store_upload(session, "book.pdf", UploadFile(BytesIO(PDF)))
    (storage / source.file_path).unlink()
    (storage / source.file_path).parent.rmdir()
    assert source.id
    await delete_source(session, source.id)
    assert "Cannot delete the folder" in caplog.text


async def test_ensure_parts(
    saved_source: int, storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    async def fake_convert(
        source: Path, output: Path, states: list[PageState]
    ) -> list[ConvertedPage]:
        calls.append(source)
        for name in ("1.jpg", "1-1.jpg", "2.jpg"):
            (output / name).write_bytes(b"image")
        if len(calls) == 1:
            raise ConversionError("Damaged file")
        return PAGES

    async def fake_embed(texts: list[str]) -> list[list[float]]:
        assert texts == ["## Sum"]
        return [[0.5] * EMBEDDING_DIMENSIONS]

    monkeypatch.setattr(sources, "convert", fake_convert)
    monkeypatch.setattr(sources, "embed", fake_embed)
    with pytest.raises(ConversionError):
        await ensure_parts(saved_source)
    assert len(files(storage)) == 1

    await asyncio.gather(ensure_parts(saved_source), ensure_parts(saved_source))
    assert len(calls) == 2
    assert len(files(storage)) == 4
    async with AsyncSession(get_engine()) as session:
        first, second = await session.exec(
            select(SourcePart)
            .where(SourcePart.source_id == saved_source)
            .order_by(col(SourcePart.page_number))
        )
        assert (first.text, first.text_boxes) == ("## Sum", PAGES[0].text_boxes)
        assert first.embedding is not None and second.embedding is None
        [image] = await session.exec(
            select(SourceImage).where(SourceImage.source_part_id == first.id)
        )
        assert (image.box, image.caption) == (BOX, "Two apples")
        for path in (first.image_path, second.image_path, image.image_path):
            assert (storage / path).read_bytes() == b"image"

    with pytest.raises(SourceNotFoundError):
        await ensure_parts(0)


async def test_failed_embedding_keeps_the_conversion(
    saved_source: int, storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders = []

    async def fake_convert(
        source: Path, output: Path, states: list[PageState]
    ) -> list[ConvertedPage]:
        folders.append(output.name)
        for name in ("1.jpg", "1-1.jpg", "2.jpg"):
            (output / name).write_bytes(b"image")
        return PAGES

    async def fake_embed(texts: list[str]) -> list[list[float]]:
        progress = sources.preparation(saved_source)
        assert (progress.activity, "".join(progress.pages)) == ("saving", "pp")
        if not failed:
            failed.append(True)
            raise ConfigurationError("EMBEDDING_ENDPOINT is not set.")
        return [[0.5] * EMBEDDING_DIMENSIONS for _ in texts]

    failed: list[bool] = []
    monkeypatch.setattr(sources, "convert", fake_convert)
    monkeypatch.setattr(sources, "embed", fake_embed)
    # The process stopped during this conversion.
    [original] = files(storage)
    stopped = (storage / original).parent / "pages-0"
    stopped.mkdir()
    (stopped / "converted.tmp").write_bytes(b"[")
    with pytest.raises(ConfigurationError):
        await ensure_parts(saved_source)
    assert sources.preparation(saved_source) == sources.Preparation()
    await ensure_parts(saved_source)
    assert len(folders) == 1
    async with AsyncSession(get_engine()) as session:
        paths = await session.exec(
            select(SourcePart.image_path)
            .where(SourcePart.source_id == saved_source)
            .order_by(col(SourcePart.page_number))
        )
        first, second = paths
    assert Path(first).parent.name == folders[0]
    assert (storage / first).exists() and (storage / second).exists()


async def test_upload_during_deletion_keeps_the_file(
    saved_source: int, storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploads: list[asyncio.Task[Source]] = []

    async def upload() -> Source:
        async with AsyncSession(get_engine(), expire_on_commit=False) as session:
            return await store_upload(session, "b.pdf", UploadFile(BytesIO(PDF)))

    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        commit = session.commit

        async def commit_during_upload() -> None:
            if not uploads:
                uploads.append(asyncio.create_task(upload()))
                await asyncio.sleep(0.1)
            await commit()

        monkeypatch.setattr(session, "commit", commit_during_upload)
        await delete_source(session, saved_source)
    source = await uploads[0]
    assert source.id != saved_source
    assert (storage / source.file_path).read_bytes() == PDF
    async with AsyncSession(get_engine()) as session:
        assert source.id
        await delete_source(session, source.id)
    assert files(storage) == []


@pytest.fixture
def replace_docling(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Callable[[str], None]:
    """Run a small script in the process of the conversion."""

    def replace(script: str) -> None:
        package = tmp_path / "api" / "services"
        package.mkdir(parents=True)
        (package / "conversion.py").write_text(script)
        monkeypatch.setattr(conversion, "BACKEND", tmp_path)

    return replace


async def test_convert_reads_result_of_each_process(
    replace_docling: Callable[[str], None],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(conversion, "count_processes", lambda: 2)
    results = [conversion.PAGES.dump_json([page]) for page in reversed(PAGES)]
    replace_docling(
        "import pathlib, sys\n"
        "print('pages 3\\nMessage\\ndone', 2 - int(sys.argv[3]))\n"
        f"pathlib.Path(sys.argv[2]).write_bytes({results!r}[int(sys.argv[3])])"
    )
    states: list[PageState] = []
    assert await convert(tmp_path / "book.pdf", tmp_path, states) == PAGES
    assert "".join(states) == "ccw"


async def test_convert_reports_failure(
    replace_docling: Callable[[str], None], tmp_path: Path
) -> None:
    replace_docling("raise ValueError('Damaged file')")
    with pytest.raises(ConversionError, match="exit code 1.*Damaged file"):
        await convert(tmp_path / "book.pdf", tmp_path, [])


async def test_cancelled_convert_stops_all_processes(
    replace_docling: Callable[[str], None],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    replace_docling("import time; time.sleep(60)")
    monkeypatch.setattr(conversion, "count_processes", lambda: 2)
    processes: list[asyncio.subprocess.Process] = []
    all_started = asyncio.Event()
    create = asyncio.create_subprocess_exec

    async def spy(*args: Any, **options: Any) -> asyncio.subprocess.Process:
        processes.append(await create(*args, **options))
        if len(processes) == 2:
            all_started.set()
        return processes[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    task = asyncio.create_task(convert(tmp_path / "book.pdf", tmp_path, []))
    await all_started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert all(process.returncode for process in processes)


def make_pdf(path: Path, *contents: str) -> None:
    """Write a PDF with one page for each content stream. The image /I is black."""
    pages = [
        f"{2 * i + 5} 0 obj <</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents "
        f"{2 * i + 6} 0 R/Resources<</Font<</F 3 0 R>>/XObject<</I 4 0 R>>>>>> endobj\n"
        f"{2 * i + 6} 0 obj <</Length {len(content)}>> stream\n{content}\nendstream "
        "endobj\n"
        for i, content in enumerate(contents)
    ]
    kids = " ".join(f"{2 * i + 5} 0 R" for i in range(len(contents)))
    path.write_text(
        "%PDF-1.4\n1 0 obj <</Type/Catalog/Pages 2 0 R>> endobj\n"
        f"2 0 obj <</Type/Pages/Count {len(contents)}/Kids[{kids}]>> endobj\n"
        "3 0 obj <</Type/Font/Subtype/Type1/BaseFont/Helvetica>> endobj\n"
        "4 0 obj <</Type/XObject/Subtype/Image/Width 1/Height 1/ColorSpace/DeviceGray"
        "/BitsPerComponent 8/Length 1>> stream\n0\nendstream endobj\n"
        + "".join(pages)
        + "trailer <</Root 1 0 R>>\n"
    )


async def upload(http: httpx2.AsyncClient, path: Path) -> str:
    content = await asyncio.to_thread(path.read_bytes)
    response = await http.post("/sources", files={"file": content})
    return f"/sources/{response.json()['id']}/pages"


async def test_pages_of_an_unread_pdf(
    http: httpx2.AsyncClient, session: AsyncSession, storage: Path, tmp_path: Path
) -> None:
    book = tmp_path / "book.pdf"
    black = "0 0 200 200 re f"
    make_pdf(book, "", black, "")
    pages = await upload(http, book)
    before = files(storage)
    page = {"page_number": 2, "pages": 3, "text": "", "text_boxes": [], "pictures": []}
    assert (await http.get(f"{pages}/2")).json() == page
    for number, color in ((1, 255), (2, 0)):
        response = await http.get(f"{pages}/{number}/image")
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["x-content-type-options"] == "nosniff"
        image = Image.open(BytesIO(response.content))
        assert image.size == (conversion.IMAGE_SIZE, conversion.IMAGE_SIZE)
        assert image.convert("L").getpixel((800, 800)) == color
    for path in (f"{pages}/4", f"{pages}/0", f"{pages}/-1", "/sources/0/pages/1"):
        assert (await http.get(path)).status_code == 404
        assert (await http.get(f"{path}/image")).status_code == 404
    assert files(storage) == before

    # The conversion ends, and it skipped page 1.
    (storage / "2.jpg").write_bytes(b"saved")
    source_id = int(pages.split("/")[2])
    session.add(
        SourcePart(
            source_id=source_id,
            page_number=2,
            text="Two",
            image_path="2.jpg",
            text_boxes=[],
        )
    )
    await session.flush()
    assert (await http.get(f"{pages}/2")).json() == page | {"text": "Two", "pages": 2}
    assert (await http.get(f"{pages}/2/image")).content == b"saved"
    assert (await http.get(f"{pages}/1/image")).status_code == 200


async def test_page_of_an_unread_image(
    http: httpx2.AsyncClient, tmp_path: Path
) -> None:
    drawing = tmp_path / "drawing.webp"
    Image.new("RGB", (30, 20)).save(drawing)
    pages = await upload(http, drawing)
    assert (await http.get(f"{pages}/1")).json()["pages"] == 1
    response = await http.get(f"{pages}/1/image")
    assert response.content == drawing.read_bytes()
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert (await http.get(f"{pages}/2")).status_code == 404
    assert (await http.get(f"{pages}/2/image")).status_code == 404


async def test_unreadable_pdf_gives_a_clear_error(
    http: httpx2.AsyncClient, tmp_path: Path
) -> None:
    damaged = tmp_path / "damaged.pdf"
    damaged.write_bytes(PDF)
    protected = tmp_path / "protected.pdf"
    make_pdf(protected, "")
    key = "0" * 64
    encryption = f"/Encrypt <</Filter/Standard/V 1/R 2/P -4/O<{key}>/U<{key}>>>"
    text = protected.read_text().replace("/Root", f"/ID[<00><00>]{encryption}/Root")
    protected.write_text(text)
    for path, reason in ((damaged, "is damaged"), (protected, "has a password")):
        pages = await upload(http, path)
        for url in (f"{pages}/1", f"{pages}/1/image"):
            response = await http.get(url)
            assert response.status_code == 422
            assert reason in response.json()["detail"]


async def test_slow_or_cancelled_drawing_stops_its_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    package = tmp_path / "api" / "services"
    package.mkdir(parents=True)
    (package / "pdf_page.py").write_text("import time; time.sleep(60)")
    monkeypatch.setattr(originals, "BACKEND", tmp_path)
    processes: list[asyncio.subprocess.Process] = []
    started = asyncio.Event()
    create = asyncio.create_subprocess_exec

    async def spy(*args: Any, **options: Any) -> asyncio.subprocess.Process:
        processes.append(await create(*args, **options))
        started.set()
        return processes[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    task = asyncio.create_task(originals.draw_page(tmp_path / "book.pdf", 1))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    monkeypatch.setattr(originals, "TIMEOUT", 0.1)
    with pytest.raises(originals.UnreadablePdfError, match="seconds"):
        await originals.draw_page(tmp_path / "book.pdf", 1)
    assert [process.returncode for process in processes] == [-9, -9]


def test_ocr_only_for_possible_scans(tmp_path: Path) -> None:
    long_text = f"BT /F 1 Tf 5 100 Td ({'A vector has a length. ' * 12}) Tj ET"
    small_image, large_image = (
        "q 50 0 0 50 0 0 cm /I Do Q",
        "q 200 0 0 200 0 0 cm /I Do Q",
    )
    path = tmp_path / "book.pdf"
    make_pdf(
        path,
        "",
        long_text,
        f"{long_text} {small_image}",
        f"{long_text} {large_image}",
        small_image,
    )
    needs_ocr = [False, False, False, True, True]
    assert conversion._pages_with_ocr(path) == needs_ocr
    assert conversion._pages_with_ocr(tmp_path / "drawing.png") == [True]


def position(
    page: int, top: float, start: int = 0, end: int = 0, *, right: float = 90
) -> ProvenanceItem:
    box = BoundingBox(
        l=10, r=right, t=200 - top, b=180 - top, coord_origin=CoordOrigin.BOTTOMLEFT
    )
    return ProvenanceItem(page_no=page, bbox=box, charspan=(start, end))


def test_build_text() -> None:
    document = DoclingDocument(name="book")
    for number in (1, 2, 3):
        document.add_page(page_no=number, size=Size(width=100, height=200))
    document.add_heading("Sum\nof numbers", prov=position(1, 0))
    document.add_text(DocItemLabel.TEXT, "a\0 \uf7d9 b", prov=position(1, 20))
    document.add_text(DocItemLabel.FORMULA, "", orig="a + b", prov=position(1, 40))
    document.add_list_item("• First", prov=position(1, 60))
    document.add_list_item("Second", True, "[2]", prov=position(1, 80))
    caption = document.add_text(DocItemLabel.CAPTION, "Apples", prov=position(1, 100))
    document.add_picture(prov=position(1, 120), caption=caption)
    cells = [
        TableCell(
            text=text,
            start_row_offset_idx=row,
            end_row_offset_idx=row + 1,
            start_col_offset_idx=0,
            end_col_offset_idx=1,
        )
        for row, text in enumerate(["a_b", "1"])
    ]
    table = TableData(num_rows=2, num_cols=1, table_cells=cells)
    caption = document.add_text(DocItemLabel.CAPTION, "Values", prov=position(1, 140))
    document.add_table(table, prov=position(1, 160), caption=caption)
    split = document.add_text(
        DocItemLabel.TEXT, "One, two three", prov=position(1, 170, 0, 4)
    )
    split.prov += [position(1, 175, 5, 8), position(2, 0, 9, 14)]
    document.add_text(DocItemLabel.TEXT, "No box", prov=position(2, 20, right=10))

    text, boxes = build_text(document, 1)
    assert text.split("\n\n") == [
        "## Sum of numbers",
        "a \ufffd b",
        "$$a + b$$",
        "- First",
        "- [2] Second",
        "Apples",
        "Values",
        "| a_b |\n| - |\n| 1 |",
        "One, two ",
    ]
    assert [text[box.start : box.end] for box in boxes] == [
        *text.split("\n\n")[:-1],
        "One, ",
        "two ",
    ]
    assert boxes[1].box == Box(left=0.1, top=0.1, right=0.9, bottom=0.2)

    text, boxes = build_text(document, 2)
    assert text == "three\n\nNo box"
    assert [(box.start, box.end) for box in boxes] == [(0, 5)]
    assert build_text(document, 3) == ("", [])


async def test_embed_sends_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    assert await embeddings.embed([]) == []

    batches = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        texts = json.loads(request.content)["input"]
        batches.append(len(texts))
        data = [
            {"index": index, "embedding": [float(text)] * EMBEDDING_DIMENSIONS}
            for index, text in enumerate(texts)
        ]
        return httpx2.Response(200, json={"data": data})

    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    client = AsyncOpenAI(base_url="http://test", api_key="key", http_client=http_client)
    monkeypatch.setattr(embeddings, "openai_client", lambda *_: client)
    monkeypatch.setenv("EMBEDDING_ENDPOINT", "http://test")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-model")

    vectors = await embeddings.embed([str(number) for number in range(33)])
    assert [vector[0] for vector in vectors] == list(range(33))
    assert sorted(batches) == [1, 32]
