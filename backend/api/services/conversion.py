"""Conversion of documents to pages with docling.

docling runs in separate processes, and each one converts a part of the pages. Thus,
the conversion can be stopped, its memory is free afterwards, and the API does not load
PyTorch.
"""

import asyncio
import logging
import math
import os
import re
import sys
from enum import StrEnum
from functools import cache
from itertools import groupby
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, TypeAdapter

from api.models.source import TextBox
from api.models.types import Box, StoredPath

if TYPE_CHECKING:
    from docling.document_converter import DocumentConverter
    from docling_core.types.doc import DoclingDocument, ProvenanceItem

logger = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parents[2]
IMAGE_SIZE = 1600
# A process keeps the full images of this number of pages in memory.
PAGES_PER_RUN = 10
# More threads do not make docling faster.
THREADS = 2
MEMORY_PER_PROCESS = 4 * 1024**3
# A page with less text, or with larger pictures, can be a scan.
MIN_TEXT = 200
MAX_PICTURE_AREA = 0.5
BULLET = re.compile(r"^[•◦▪■●◼‣·]\s+")
# Surrogates, and private characters of fonts without a Unicode table.
UNKNOWN_CHARACTERS = re.compile("[\ud800-\uf8ff]")
# The processes write these lines: the number of pages, and each finished page.
PROGRESS = re.compile(rb"(pages|done) (\d+)\s*")


class ConversionError(RuntimeError):
    pass


class PageState(StrEnum):
    """One letter for each state, so that the states of a document are a short text."""

    WAITING = "w"
    CONVERTED = "c"
    PREPARED = "p"
    READ = "r"
    IN_DRAFT = "d"
    FAILED = "f"


class ConvertedPicture(BaseModel):
    image: StoredPath
    box: Box
    caption: str | None


class ConvertedPage(BaseModel):
    """One page. The image paths are relative to the output folder."""

    page_number: int
    text: str
    text_boxes: list[TextBox]
    image: StoredPath
    pictures: list[ConvertedPicture]


PAGES = TypeAdapter(list[ConvertedPage])


def count_processes() -> int:
    """Use half of the processors, because docling also runs its stages in parallel."""
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    processors = (os.cpu_count() or 1) // (2 * THREADS)
    return max(1, min(processors, memory // MEMORY_PER_PROCESS))


async def convert(
    source: Path, output: Path, states: list[PageState]
) -> list[ConvertedPage]:
    """Convert a PDF file or an image, and write the page images to the folder.

    The empty list gets the state of each page when the number of pages is known.
    """
    count = count_processes()
    tasks = [
        asyncio.create_task(_convert_part(source, output, index, count, states))
        for index in range(count)
    ]
    try:
        parts = [await task for task in tasks]
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    pages = sorted(
        (page for part in parts for page in part), key=lambda page: page.page_number
    )
    if not pages:
        raise ConversionError("The document has no pages.")
    return pages


async def _convert_part(
    source: Path, output: Path, index: int, count: int, states: list[PageState]
) -> list[ConvertedPage]:
    result = output / f"pages-{index}.json"
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "api.services.conversion",
        str(source),
        str(result),
        str(index),
        str(count),
        cwd=BACKEND,
        env={**os.environ, "TQDM_DISABLE": "1"},
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    if process.stdout is None or process.stderr is None:
        raise ConversionError("The process has no output.")
    try:
        stderr, _ = await asyncio.gather(
            process.stderr.read(), _follow(process.stdout, states)
        )
        await process.wait()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    log = stderr.decode(errors="replace").strip()
    if log:
        logger.warning("Messages of the conversion of %s:\n%s", source, log[-4000:])
    if process.returncode:
        reason = log.rsplit("\n", 1)[-1].rsplit(": ", 1)[-1][:200] or "no message"
        raise ConversionError(
            f"docling cannot convert the document (exit code {process.returncode}): "
            f"{reason}"
        )
    pages = PAGES.validate_json(await asyncio.to_thread(result.read_bytes))
    await asyncio.to_thread(result.unlink)
    return pages


async def _follow(stdout: asyncio.StreamReader, states: list[PageState]) -> None:
    async for line in stdout:
        if not (match := PROGRESS.fullmatch(line)):
            continue
        number = int(match[2])
        if match[1] == b"done":
            states[number - 1] = PageState.CONVERTED
        elif not states:
            states += [PageState.WAITING] * number


def build_text(
    document: DoclingDocument, page_number: int
) -> tuple[str, list[TextBox]]:
    """Return the page as Markdown, and the position of each block of the text."""
    text = ""
    text_boxes = []
    table_level = None
    for item, level in document.iterate_items(page_no=page_number):
        label = getattr(item, "label", None)
        # The Markdown of a table already contains the text of its cells.
        if table_level is not None and level > table_level:
            if label not in ("caption", "footnote"):
                continue
        else:
            table_level = level if label in ("table", "document_index") else None
        segments = [
            (segment, prov)
            for segment, prov in _segments(document, item)
            if prov.page_no == page_number
        ]
        if not any(segment.strip() for segment, _ in segments):
            continue
        if text:
            text += "\n\n"
        for segment, prov in segments:
            start = len(text)
            text += segment
            box = _box(document, prov)
            if segment and box:
                text_boxes.append(TextBox(start=start, end=len(text), box=box))
    return text, text_boxes


def _segments(document: DoclingDocument, item: Any) -> list[tuple[str, ProvenanceItem]]:
    """Return the Markdown of an item, with one segment for each position."""
    if not item.prov:
        return []
    if item.label in ("table", "document_index"):
        return [(_clean(_table(document, item), keep_lines=True), item.prov[0])]
    text = getattr(item, "text", "") or getattr(item, "orig", "")
    if not text.strip():
        return []

    starts = [prov.charspan[0] for prov in item.prov]
    if (
        starts[0] == 0
        and starts == sorted(set(starts))
        and item.prov[-1].charspan[1] == len(text)
    ):
        ends = [*starts[1:], len(text)]
        parts = [text[start:end] for start, end in zip(starts, ends, strict=True)]
    else:
        parts = [text]
    parts = [_clean(part, keep_lines=item.label == "code") for part in parts]

    match item.label:
        case "title" | "section_header":
            parts[0] = f"## {parts[0]}"
        case "list_item":
            marker = f"{item.marker} " if item.enumerated and item.marker else ""
            parts[0] = f"- {marker}{BULLET.sub('', parts[0])}"
        case "formula":
            parts[0] = f"$${parts[0]}"
            parts[-1] += "$$"
        case "code":
            parts[0] = f"```\n{parts[0]}"
            parts[-1] += "\n```"
    return list(zip(parts, item.prov, strict=False))


def _table(document: DoclingDocument, table: Any) -> str:
    from docling_core.transforms.serializer.markdown import (
        MarkdownDocSerializer,
        MarkdownParams,
    )

    serializer = MarkdownDocSerializer(
        doc=document,
        params=MarkdownParams(
            compact_tables=True, escape_html=False, escape_underscores=False
        ),
    )
    # Captions and footnotes are separate items of the page.
    table = table.model_copy(update={"captions": [], "footnotes": []})
    return serializer.serialize(item=table).text


def _clean(text: str, *, keep_lines: bool = False) -> str:
    text = UNKNOWN_CHARACTERS.sub("\ufffd", text.replace("\0", ""))
    return text if keep_lines else re.sub(r"\s+", " ", text)


def _box(document: DoclingDocument, prov: ProvenanceItem) -> Box | None:
    size = document.pages[prov.page_no].size
    corners = prov.bbox.to_top_left_origin(size.height).normalized(size).as_tuple()
    left, top, right, bottom = (min(max(value, 0.0), 1.0) for value in corners)
    if left >= right or top >= bottom:
        return None
    return Box(left=left, top=top, right=right, bottom=bottom)


def _pages_with_ocr(source: Path) -> list[bool]:
    """Tell for each page if its text layer is not sufficient."""
    if source.suffix != ".pdf":
        print("pages 1", flush=True)
        return [True]
    import pypdfium2
    from docling.utils.text_quality import is_broken_text_layer
    from pypdfium2.raw import FPDF_PAGEOBJ_IMAGE

    def needs_ocr(page: pypdfium2.PdfPage) -> bool:
        text = page.get_textpage().get_text_bounded()
        if len(text) < MIN_TEXT:
            return any(page.get_objects(max_depth=1))
        width, height = page.get_size()
        area = 0.0
        for picture in page.get_objects(filter=[FPDF_PAGEOBJ_IMAGE]):
            left, bottom, right, top = picture.get_bounds()
            area += (right - left) * (top - bottom)
        return area > MAX_PICTURE_AREA * width * height or is_broken_text_layer(text)

    with pypdfium2.PdfDocument(source) as document:
        print("pages", len(document), flush=True)
        return [needs_ocr(page) for page in document]


def _run_docling(source: Path, result: Path, index: int, count: int) -> None:
    """Convert each run of pages that belongs to this process."""
    with_ocr = _pages_with_ocr(source)
    pages: list[ConvertedPage] = []
    for start in range(index * PAGES_PER_RUN, len(with_ocr), count * PAGES_PER_RUN):
        numbers = range(start, min(start + PAGES_PER_RUN, len(with_ocr)))
        for ocr, group in groupby(numbers, key=with_ocr.__getitem__):
            run = list(group)
            pages += _convert_run(source, result.parent, run[0] + 1, run[-1] + 1, ocr)
            for page in run:
                print("done", page + 1, flush=True)
    result.write_bytes(PAGES.dump_json(pages))


@cache
def _converter(*, ocr: bool) -> DocumentConverter:
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.object_detection_engine_options import (
        OnnxRuntimeObjectDetectionEngineOptions,
    )
    from docling.datamodel.pipeline_options import (
        LayoutObjectDetectionOptions,
        PdfPipelineOptions,
        RapidOcrOptions,
    )
    from docling.document_converter import (
        DocumentConverter,
        ImageFormatOption,
        PdfFormatOption,
    )

    logging.disable(logging.WARNING)
    options = PdfPipelineOptions(
        accelerator_options=AcceleratorOptions(num_threads=THREADS),
        # The same layout model is faster with ONNX Runtime than with PyTorch.
        layout_options=LayoutObjectDetectionOptions(
            engine_options=OnnxRuntimeObjectDetectionEngineOptions()
        ),
        do_ocr=ocr,
        # OCR also reads the pages that have fonts without a Unicode table.
        ocr_options=RapidOcrOptions(replace_broken_text_layer=True),
        generate_page_images=True,
        images_scale=2.5,
    )
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.IMAGE],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=options),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=options),
        },
    )


def _convert_run(
    source: Path, output: Path, first: int, last: int, ocr: bool
) -> list[ConvertedPage]:
    result = _converter(ocr=ocr).convert(source, page_range=(first, last))
    for error in result.errors:
        print(error.error_message, file=sys.stderr)

    pages = []
    for number, page in sorted(result.document.pages.items()):
        image = page.image.pil_image if page.image else None
        if image is None:
            print(f"Page {number} has no image. It is skipped.", file=sys.stderr)
            continue
        image = image.convert("RGB")
        pictures = []
        for picture in result.document.pictures:
            prov = picture.prov[0] if picture.prov else None
            if not prov or prov.page_no != number:
                continue
            box = _box(result.document, prov)
            if not box:
                continue
            name = f"{number}-{len(pictures) + 1}.jpg"
            image.crop(
                (
                    math.floor(box.left * image.width),
                    math.floor(box.top * image.height),
                    math.ceil(box.right * image.width),
                    math.ceil(box.bottom * image.height),
                )
            ).save(output / name, quality=90)
            caption = _clean(picture.caption_text(result.document)).strip()
            pictures.append(
                ConvertedPicture(image=name, box=box, caption=caption or None)
            )
        image.thumbnail((IMAGE_SIZE, IMAGE_SIZE))
        image.save(output / f"{number}.jpg", quality=85)
        text, text_boxes = build_text(result.document, number)
        if source.suffix != ".pdf" and not text_boxes and not pictures:
            # References need a target, also in a drawing without text.
            full = Box(left=0, top=0, right=1, bottom=1)
            pictures.append(
                ConvertedPicture(image=f"{number}.jpg", box=full, caption=None)
            )
        pages.append(
            ConvertedPage(
                page_number=number,
                text=text,
                text_boxes=text_boxes,
                image=f"{number}.jpg",
                pictures=pictures,
            )
        )
    return pages


if __name__ == "__main__":
    _run_docling(
        Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    )
