import asyncio
import hashlib
import logging
import shutil
import tempfile
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path, PurePath
from typing import BinaryIO
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.db import get_engine
from api.models import Ingestion, Source, SourceImage, SourcePart
from api.models.ingestion import OPEN_STEPS
from api.models.source import SourceKind
from api.services.conversion import PAGES, ConvertedPage, PageState, convert
from api.services.embeddings import embed
from api.services.formulas import add_latex

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 100 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
# A folder with this file has a complete conversion that is not in the database yet.
PAGES_FILE = "converted.json"

# The models of docling need some gigabytes of memory for each conversion.
_one_conversion = asyncio.Lock()


class Activity(StrEnum):
    QUEUED = "queued"
    CONVERTING = "converting"
    FORMULAS = "formulas"
    SAVING = "saving"
    READING = "reading"


@dataclass
class Preparation:
    """The progress of a document that has no pages in the database yet."""

    activity: Activity = Activity.CONVERTING
    pages: list[PageState] = field(default_factory=list)


_preparations: dict[int, Preparation] = {}


class SourceNotFoundError(LookupError):
    pass


class SourceInUseError(ValueError):
    pass


class UnsupportedFileError(ValueError):
    pass


class FileTooLargeError(ValueError):
    pass


def _file_type(start: bytes) -> tuple[SourceKind, str, str]:
    """Return the kind, the media type and the extension."""
    if start.startswith(b"%PDF-"):
        return SourceKind.DOCUMENT, "application/pdf", "pdf"
    if start.startswith(b"\x89PNG\r\n\x1a\n"):
        return SourceKind.IMAGE, "image/png", "png"
    if start.startswith(b"\xff\xd8\xff"):
        return SourceKind.IMAGE, "image/jpeg", "jpg"
    if start.startswith(b"RIFF") and start[8:12] == b"WEBP":
        return SourceKind.IMAGE, "image/webp", "webp"
    raise UnsupportedFileError("The file is not a PDF, PNG, JPEG or WebP file.")


async def store_upload(
    session: AsyncSession, file_name: str, content: UploadFile
) -> Source:
    """Store the file, add its source and commit. The same content is stored once."""
    chunk = await content.read(CHUNK_SIZE)
    kind, media_type, extension = _file_type(chunk)
    storage = get_settings().storage_dir
    folder = storage / "sources"
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    with tempfile.NamedTemporaryFile(
        dir=folder, prefix="upload-", delete=False
    ) as file:
        upload = Path(file.name)
        try:
            while chunk:
                size += len(chunk)
                if size > MAX_FILE_SIZE:
                    raise FileTooLargeError(
                        f"The file is larger than {MAX_FILE_SIZE // 1024**2} MiB."
                    )
                digest.update(chunk)
                await asyncio.to_thread(file.write, chunk)
                chunk = await content.read(CHUNK_SIZE)
        except BaseException:
            await asyncio.to_thread(upload.unlink)
            raise
    try:
        sha256 = digest.hexdigest()
        source = Source(
            title=PurePath(file_name.replace("\0", "")).stem[:200] or "Document",
            kind=kind,
            file_path=f"sources/{sha256}/original.{extension}",
            media_type=media_type,
            sha256=sha256,
        )
        return await _save_source(session, source, upload)
    finally:
        await asyncio.to_thread(upload.unlink, missing_ok=True)


async def store_file(session: AsyncSession, path: Path) -> Source:
    """Store a local file as an upload."""
    with await asyncio.to_thread(_open, path) as file:
        return await store_upload(session, path.name, UploadFile(file))


def _open(path: Path) -> BinaryIO:
    return path.open("rb")


async def _save_source(session: AsyncSession, source: Source, upload: Path) -> Source:
    path = get_settings().storage_dir / source.file_path
    await _lock_folder(session, source.sha256)
    if existing := await _find_source(session, source.sha256):
        await asyncio.to_thread(_move, upload, path, replace=False)
        return existing

    await asyncio.to_thread(_move, upload, path)
    session.add(source)
    try:
        await session.commit()
    except Exception:
        await asyncio.to_thread(path.unlink, missing_ok=True)
        raise
    return source


async def _lock_folder(session: AsyncSession, sha256: str) -> None:
    """Let parallel uploads and deletions of a document wait for the transaction."""
    await session.exec(select(func.pg_advisory_xact_lock(int(sha256[:15], 16))))


async def _find_source(session: AsyncSession, sha256: str) -> Source | None:
    return (await session.exec(select(Source).where(Source.sha256 == sha256))).first()


def _move(upload: Path, path: Path, *, replace: bool = True) -> None:
    if replace or not path.exists():
        path.parent.mkdir(exist_ok=True)
        upload.replace(path)


def preparation(source_id: int) -> Preparation:
    if source_id in _preparations:
        return _preparations[source_id]
    queued = _one_conversion.locked()
    return Preparation(Activity.QUEUED if queued else Activity.CONVERTING)


async def ensure_parts(source_id: int) -> None:
    """Convert the source and save its pages, if it has no pages."""
    async with _one_conversion:
        async with AsyncSession(get_engine(), expire_on_commit=False) as session:
            source = await session.get(Source, source_id)
            if source is None:
                raise SourceNotFoundError(f"The source {source_id} does not exist.")
            if await _used_folder(session, source_id):
                return

        progress = _preparations[source_id] = Preparation()
        try:
            await _prepare(source_id, source.file_path, progress)
        finally:
            del _preparations[source_id]


async def _prepare(source_id: int, file_path: str, progress: Preparation) -> None:
    storage = get_settings().storage_dir
    output, pages = await _convert(storage / file_path, progress.pages)
    # A kept conversion has no states yet, and docling can skip a page.
    count = max(len(progress.pages), pages[-1].page_number)
    progress.pages = [PageState.FAILED] * count
    for page in pages:
        progress.pages[page.page_number - 1] = PageState.CONVERTED
    progress.activity = Activity.FORMULAS
    pages = await add_latex(pages, output, progress.pages)
    progress.activity = Activity.SAVING
    vectors = iter(await embed([page.text for page in pages if page.text]))
    embeddings = [next(vectors) if page.text else None for page in pages]
    folder = output.relative_to(storage)
    if await _save_parts(source_id, folder, pages, embeddings) == folder:
        await asyncio.to_thread((output / PAGES_FILE).unlink, missing_ok=True)
    else:
        await _delete_folder(output)


async def _convert(
    path: Path, states: list[PageState]
) -> tuple[Path, list[ConvertedPage]]:
    """Return the folder and the pages of a kept conversion or of a new one."""

    def find() -> Path | None:
        return next(path.parent.glob(f"pages-*/{PAGES_FILE}"), None)

    if kept := await asyncio.to_thread(find):
        content = await asyncio.to_thread(kept.read_bytes)
        return kept.parent, PAGES.validate_json(content)
    output = path.parent / f"pages-{uuid4().hex}"
    await asyncio.to_thread(output.mkdir)
    try:
        pages = await convert(path, output, states)
        # The rename makes the file visible only when it is complete.
        file = output / "converted.tmp"
        await asyncio.to_thread(file.write_bytes, PAGES.dump_json(pages))
        await asyncio.to_thread(file.replace, output / PAGES_FILE)
    except BaseException:
        await _delete_folder(output)
        raise
    return output, pages


async def _used_folder(session: AsyncSession, source_id: int) -> PurePath | None:
    """Return the folder of the saved pages, relative to the storage folder."""
    paths = select(SourcePart.image_path).where(SourcePart.source_id == source_id)
    path = (await session.exec(paths.limit(1))).first()
    return PurePath(path).parent if path else None


async def _save_parts(
    source_id: int,
    folder: PurePath,
    pages: list[ConvertedPage],
    embeddings: list[list[float] | None],
) -> PurePath:
    """Save all pages, if a different process did not save them. Return their folder."""
    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        if await session.get(Source, source_id, with_for_update=True) is None:
            raise SourceNotFoundError(f"The source {source_id} does not exist.")
        if used := await _used_folder(session, source_id):
            return used
        parts = [
            SourcePart(
                source_id=source_id,
                page_number=page.page_number,
                text=page.text,
                image_path=(folder / page.image).as_posix(),
                text_boxes=page.text_boxes,
                embedding=embedding,
            )
            for page, embedding in zip(pages, embeddings, strict=True)
        ]
        session.add_all(parts)
        await session.flush()
        for part, page in zip(parts, pages, strict=True):
            session.add_all(
                SourceImage(
                    source_part_id=part.id,  # ty: ignore[invalid-argument-type]
                    image_path=(folder / picture.image).as_posix(),
                    box=picture.box,
                    caption=picture.caption,
                )
                for picture in page.pictures
            )
        await session.commit()
    return folder


async def list_sources(session: AsyncSession) -> list[tuple[Source, int]]:
    """Return each source with its number of pages. It is 0 before the conversion."""
    rows = await session.exec(
        select(Source, func.count(col(SourcePart.id)))
        .outerjoin(SourcePart)
        .group_by(col(Source.id))
        .order_by(col(Source.id))
    )
    return list(rows)


async def rename_source(session: AsyncSession, source_id: int, title: str) -> Source:
    source = await session.get(Source, source_id)
    if source is None:
        raise SourceNotFoundError(f"The source {source_id} does not exist.")
    source.title = title
    await session.commit()
    return source


async def find_file(stored_path: str) -> Path:
    """Return the full path of a file that is in the storage folder."""

    def find() -> Path:
        storage = get_settings().storage_dir.resolve()
        path = (storage / stored_path).resolve()
        if not path.is_relative_to(storage) or not path.is_file():
            raise SourceNotFoundError("The file does not exist.")
        return path

    return await asyncio.to_thread(find)


async def find_original(session: AsyncSession, source_id: int) -> tuple[Source, Path]:
    """Return the source and its file, and release the database connection."""
    source = await session.get(Source, source_id)
    if source is None:
        raise SourceNotFoundError(f"The source {source_id} does not exist.")
    await session.commit()
    return source, await find_file(source.file_path)


async def delete_source(session: AsyncSession, source_id: int) -> None:
    """Delete the source and its pages, commit, and delete its files."""
    source = await session.get(Source, source_id, with_for_update=True)
    if source is None:
        raise SourceNotFoundError(f"The source {source_id} does not exist.")
    open_ingestion = select(Ingestion.id).where(
        Ingestion.source_id == source_id, col(Ingestion.step).in_(OPEN_STEPS)
    )
    if (await session.exec(open_ingestion)).first():
        raise SourceInUseError(f"An open ingestion uses the source {source_id}.")
    try:
        async with session.begin_nested():
            await session.delete(source)
    except IntegrityError as error:
        raise SourceInUseError(
            f"The source {source_id} is in use by references."
        ) from error
    # An upload of the same document waits, and then adds a new source.
    await _lock_folder(session, source.sha256)
    await session.commit()
    await _lock_folder(session, source.sha256)
    if not await _find_source(session, source.sha256):
        await _delete_folder(get_settings().storage_dir / "sources" / source.sha256)
    await session.commit()


async def _delete_folder(folder: Path) -> None:
    try:
        await asyncio.to_thread(shutil.rmtree, folder)
    except OSError:
        logger.exception("Cannot delete the folder %s", folder)
