from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel

from api.db import SessionDep
from api.models import Source
from api.models.source import SourceKind
from api.services import sources

router = APIRouter(prefix="/sources", tags=["sources"])

# The multipart format adds some bytes to the file.
MAX_BODY_SIZE = sources.MAX_FILE_SIZE + 64 * 1024


class SourceRead(BaseModel):
    id: int
    title: str
    kind: SourceKind
    media_type: str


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


@router.get("", response_model=list[SourceRead])
async def list_sources(session: SessionDep) -> list[Source]:
    return await sources.list_sources(session)


@router.delete(
    "/{source_id}",
    status_code=204,
    responses={
        404: {"description": "The source does not exist."},
        409: {"description": "References use the source."},
    },
)
async def delete_source(session: SessionDep, source_id: int) -> None:
    try:
        await sources.delete_source(session, source_id)
    except sources.SourceNotFoundError as error:
        raise HTTPException(404, str(error)) from error
    except sources.SourceInUseError as error:
        raise HTTPException(409, str(error)) from error
