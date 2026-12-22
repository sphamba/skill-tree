import asyncio
import hashlib
import logging
import shutil
import tempfile
from pathlib import Path, PurePath
from typing import BinaryIO
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.db import get_engine
from api.models import Source, SourceImage, SourcePart
from api.models.source import SourceKind
from api.services.conversion import ConvertedPage, convert
from api.services.embeddings import embed
from api.services.formulas import add_latex

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 100 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024

# The models of docling need some gigabytes of memory for each conversion.
_one_conversion = asyncio.Lock()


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
            title=PurePath(file_name.replace("\0", "")).stem or "Document",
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
    same_content = select(Source).where(Source.sha256 == source.sha256)
    existing = (await session.exec(same_content)).first()
    if existing is None:
        try:
            async with session.begin_nested():
                session.add(source)
        except IntegrityError:
            # A parallel upload of the same content was faster.
            existing = (await session.exec(same_content)).one()
    if existing:
        await asyncio.to_thread(_move, upload, path, replace=False)
        return existing

    await asyncio.to_thread(_move, upload, path)
    try:
        await session.commit()
    except Exception:
        await asyncio.to_thread(path.unlink, missing_ok=True)
        raise
    return source


def _move(upload: Path, path: Path, *, replace: bool = True) -> None:
    if replace or not path.exists():
        path.parent.mkdir(exist_ok=True)
        upload.replace(path)


async def ensure_parts(source_id: int) -> None:
    """Convert the source and save its pages, if it has no pages."""
    async with _one_conversion:
        async with AsyncSession(get_engine(), expire_on_commit=False) as session:
            source = await session.get(Source, source_id)
            if source is None:
                raise SourceNotFoundError(f"The source {source_id} does not exist.")
            if await _has_parts(session, source_id):
                return

        storage = get_settings().storage_dir
        path = storage / source.file_path
        output = path.parent / f"pages-{uuid4().hex}"
        await asyncio.to_thread(output.mkdir)
        try:
            pages = await add_latex(await convert(path, output), output)
            vectors = iter(await embed([page.text for page in pages if page.text]))
            embeddings = [next(vectors) if page.text else None for page in pages]
        except BaseException:
            await _delete_folder(output)
            raise
        # If this fails, the images stay, because the commit can be complete.
        folder = output.relative_to(storage)
        if not await _save_parts(source_id, folder, pages, embeddings):
            await _delete_folder(output)


async def _has_parts(session: AsyncSession, source_id: int) -> bool:
    parts = select(SourcePart.id).where(SourcePart.source_id == source_id).limit(1)
    return (await session.exec(parts)).first() is not None


async def _save_parts(
    source_id: int,
    folder: PurePath,
    pages: list[ConvertedPage],
    embeddings: list[list[float] | None],
) -> bool:
    """Save all pages. Return False if a different process already saved them."""
    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        if await session.get(Source, source_id, with_for_update=True) is None:
            raise SourceNotFoundError(f"The source {source_id} does not exist.")
        if await _has_parts(session, source_id):
            return False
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
    return True


async def list_sources(session: AsyncSession) -> list[tuple[Source, int]]:
    """Return each source with its number of pages. It is 0 before the conversion."""
    rows = await session.exec(
        select(Source, func.count(col(SourcePart.id)))
        .outerjoin(SourcePart)
        .group_by(col(Source.id))
        .order_by(col(Source.id))
    )
    return list(rows)


async def find_file(stored_path: str) -> Path:
    """Return the full path of a file that is in the storage folder."""

    def find() -> Path:
        storage = get_settings().storage_dir.resolve()
        path = (storage / stored_path).resolve()
        if not path.is_relative_to(storage) or not path.is_file():
            raise SourceNotFoundError("The file does not exist.")
        return path

    return await asyncio.to_thread(find)


async def delete_source(session: AsyncSession, source_id: int) -> None:
    """Delete the source and its pages, commit, and delete its files."""
    source = await session.get(Source, source_id)
    if source is None:
        raise SourceNotFoundError(f"The source {source_id} does not exist.")
    try:
        async with session.begin_nested():
            await session.delete(source)
    except IntegrityError as error:
        raise SourceInUseError(
            f"The source {source_id} is in use by references."
        ) from error
    await session.commit()
    await _delete_folder(get_settings().storage_dir / "sources" / source.sha256)


async def _delete_folder(folder: Path) -> None:
    try:
        await asyncio.to_thread(shutil.rmtree, folder)
    except OSError:
        logger.exception("Cannot delete the folder %s", folder)
