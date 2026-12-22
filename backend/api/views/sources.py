from collections import defaultdict
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlmodel import col, func, select

from api.db import SessionDep
from api.models import Source, SourceImage, SourcePart, SubjectSource
from api.models.source import SourceKind, TextBox
from api.models.types import Box, TrimmedText
from api.services import sources

router = APIRouter(prefix="/sources", tags=["sources"])

# The multipart format adds some bytes to the file.
MAX_BODY_SIZE = sources.MAX_FILE_SIZE + 64 * 1024


class SourceRead(BaseModel):
    id: int
    title: str
    kind: SourceKind
    media_type: str


class SourceSummary(SourceRead):
    pages: int
    """0 before the conversion."""
    subject_ids: list[int]


class Picture(BaseModel):
    id: int
    box: Box
    caption: str | None


class SourcePage(BaseModel):
    source_part_id: int
    page_number: int
    pages: int
    text: str
    text_boxes: list[TextBox]
    pictures: list[Picture]


@router.post(
    "",
    status_code=201,
    response_model=SourceRead,
    max_body_size=MAX_BODY_SIZE,
    responses={
        413: {"description": "The file is too large."},
        415: {"description": "The file type is not supported."},
    },
)
async def upload_source(session: SessionDep, file: UploadFile) -> Source:
    try:
        return await sources.store_upload(session, file.filename or "", file)
    except sources.UnsupportedFileError as error:
        raise HTTPException(415, str(error)) from error
    except sources.FileTooLargeError as error:
        raise HTTPException(413, str(error)) from error


@router.get("")
async def list_sources(session: SessionDep) -> list[SourceSummary]:
    rows = await sources.list_sources(session)
    subject_ids = defaultdict(list)
    for link in await session.exec(
        select(SubjectSource).order_by(col(SubjectSource.subject_id))
    ):
        subject_ids[link.source_id].append(link.subject_id)
    return [
        SourceSummary(
            **source.model_dump(), pages=pages, subject_ids=subject_ids[source.id]
        )
        for source, pages in rows
    ]


@router.get("/{source_id}/pages/{page_number}")
async def read_page(
    session: SessionDep, source_id: int, page_number: int
) -> SourcePage:
    row = (
        await session.exec(
            select(SourcePart.id, SourcePart.text, SourcePart.text_boxes).where(
                SourcePart.source_id == source_id,
                SourcePart.page_number == page_number,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(404, "Page not found")
    part_id, text, text_boxes = row
    pages = await session.exec(
        select(func.count())
        .select_from(SourcePart)
        .where(SourcePart.source_id == source_id)
    )
    pictures = await session.exec(
        select(SourceImage)
        .where(SourceImage.source_part_id == part_id)
        .order_by(col(SourceImage.id))
    )
    return SourcePage(
        source_part_id=part_id,
        page_number=page_number,
        pages=pages.one(),
        text=text,
        text_boxes=text_boxes,
        pictures=[
            Picture.model_validate(picture, from_attributes=True)
            for picture in pictures
        ],
    )


IMAGE_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"image/jpeg": {}}, "description": "The image."},
    404: {"description": "The image does not exist."},
}


@router.get(
    "/{source_id}/pages/{page_number}/image",
    response_class=FileResponse,
    responses=IMAGE_RESPONSES,
)
async def read_page_image(
    session: SessionDep, source_id: int, page_number: int
) -> FileResponse:
    paths = await session.exec(
        select(SourcePart.image_path).where(
            SourcePart.source_id == source_id, SourcePart.page_number == page_number
        )
    )
    return await image_response(paths.first())


@router.get(
    "/{source_id}/images/{image_id}",
    response_class=FileResponse,
    responses=IMAGE_RESPONSES,
)
async def read_picture(
    session: SessionDep, source_id: int, image_id: int
) -> FileResponse:
    paths = await session.exec(
        select(SourceImage.image_path)
        .join(SourcePart)
        .where(SourceImage.id == image_id, SourcePart.source_id == source_id)
    )
    return await image_response(paths.first())


async def image_response(stored_path: str | None) -> FileResponse:
    if stored_path is None:
        raise HTTPException(404, "Image not found")
    try:
        path = await sources.find_file(stored_path)
    except sources.SourceNotFoundError as error:
        raise HTTPException(404, str(error)) from error
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})


@router.patch(
    "/{source_id}",
    response_model=SourceRead,
    responses={404: {"description": "The source does not exist."}},
)
async def rename_source(
    session: SessionDep, source_id: int, title: Annotated[TrimmedText, Body(embed=True)]
) -> Source:
    try:
        return await sources.rename_source(session, source_id, title)
    except sources.SourceNotFoundError as error:
        raise HTTPException(404, str(error)) from error


@router.delete(
    "/{source_id}",
    status_code=204,
    responses={
        404: {"description": "The source does not exist."},
        409: {"description": "References or an open ingestion use the source."},
    },
)
async def delete_source(session: SessionDep, source_id: int) -> None:
    try:
        await sources.delete_source(session, source_id)
    except sources.SourceNotFoundError as error:
        raise HTTPException(404, str(error)) from error
    except sources.SourceInUseError as error:
        raise HTTPException(409, str(error)) from error
