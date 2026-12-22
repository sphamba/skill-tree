from fastapi import APIRouter, status
from sqlmodel import SQLModel, col, select

from api.db import SessionDep
from api.models import Subject
from api.models.types import Text

router = APIRouter(prefix="/subjects", tags=["subjects"])


class SubjectInput(SQLModel):
    title: Text
    description: str = ""
    language: Text = "English"


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_subject(session: SessionDep, data: SubjectInput) -> Subject:
    subject = Subject.model_validate(data)
    session.add(subject)
    await session.commit()
    return subject


@router.get("")
async def list_subjects(session: SessionDep) -> list[Subject]:
    return list(await session.exec(select(Subject).order_by(col(Subject.id))))
