from collections import defaultdict

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy import and_
from sqlalchemy.orm import defer
from sqlmodel import SQLModel, col, func, select

from api.db import SessionDep
from api.models import (
    Concept,
    ConceptParent,
    ConceptPrerequisite,
    Subject,
    SubjectSource,
    Theme,
)
from api.models.types import Text
from api.services.completions import concept_progress
from api.services.icons import read_icon
from api.views.ingestions import require

router = APIRouter(prefix="/subjects", tags=["subjects"])


class SubjectInput(SQLModel):
    title: Text
    description: str = ""
    language: Text = "English"


class ThemeRead(BaseModel):
    id: int
    title: str
    icon: str | None
    """A safe SVG. Its colors are CSS variables, for example --drawing-line."""


class ThemeProgress(ThemeRead):
    concepts: int
    """Without the concepts that the sources do not explain."""
    concepts_completed: int


class SubjectProgress(BaseModel):
    id: int
    title: str
    description: str
    language: str
    icon: str | None
    source_ids: list[int]
    themes: list[ThemeProgress]


class ConceptNode(BaseModel):
    id: int
    theme_id: int
    title: str
    description: str
    icon: str | None
    from_sources: bool
    parent_ids: list[int]
    """The required concepts in the same theme."""
    prerequisite_ids: list[int]
    """The required concepts in other themes."""
    exercises: int
    exercises_passed: int
    completed: bool


class SubjectTree(BaseModel):
    themes: list[ThemeRead]
    concepts: list[ConceptNode]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_subject(session: SessionDep, data: SubjectInput) -> Subject:
    subject = Subject.model_validate(data)
    session.add(subject)
    await session.commit()
    return subject


@router.get("")
async def list_subjects(session: SessionDep) -> list[SubjectProgress]:
    subjects = await session.exec(select(Subject).order_by(col(Subject.id)))
    source_ids = defaultdict(list)
    for link in await session.exec(
        select(SubjectSource).order_by(col(SubjectSource.source_id))
    ):
        source_ids[link.subject_id].append(link.source_id)

    progress = concept_progress()
    themes = defaultdict(list)
    for theme, concepts, completed in await session.exec(
        select(
            Theme,
            func.count(progress.c.concept_id),
            func.count(progress.c.concept_id).filter(progress.c.completed),
        )
        .outerjoin(
            Concept,
            and_(col(Concept.theme_id) == col(Theme.id), col(Concept.from_sources)),
        )
        .outerjoin(progress, progress.c.concept_id == col(Concept.id))
        .group_by(col(Theme.id))
        .order_by(col(Theme.position), col(Theme.id))
    ):
        themes[theme.subject_id].append(
            ThemeProgress(
                id=theme.id,  # ty: ignore[invalid-argument-type]
                title=theme.title,
                icon=await read_icon(theme.icon_path),
                concepts=concepts,
                concepts_completed=completed,
            )
        )
    return [
        SubjectProgress(
            **subject.model_dump(exclude={"icon_path"}),
            icon=await read_icon(subject.icon_path),
            source_ids=source_ids[subject.id],
            themes=themes[subject.id],
        )
        for subject in subjects
    ]


@router.get("/{subject_id}/tree")
async def read_tree(session: SessionDep, subject_id: int) -> SubjectTree:
    await require(session, Subject, subject_id)
    themes = await session.exec(
        select(Theme)
        .where(Theme.subject_id == subject_id)
        .order_by(col(Theme.position), col(Theme.id))
    )
    parent_ids = defaultdict(list)
    for parent in await session.exec(
        select(ConceptParent)
        .join(Theme, col(Theme.id) == col(ConceptParent.theme_id))
        .where(Theme.subject_id == subject_id)
        .order_by(col(ConceptParent.parent_id))
    ):
        parent_ids[parent.concept_id].append(parent.parent_id)
    prerequisite_ids = defaultdict(list)
    for link in await session.exec(
        select(ConceptPrerequisite)
        .where(ConceptPrerequisite.subject_id == subject_id)
        .order_by(col(ConceptPrerequisite.prerequisite_id))
    ):
        prerequisite_ids[link.concept_id].append(link.prerequisite_id)

    progress = concept_progress()
    concepts = await session.exec(
        select(Concept, progress.c.exercises, progress.c.passed, progress.c.completed)
        .options(defer(Concept.embedding))  # ty: ignore[invalid-argument-type]
        .join(progress, progress.c.concept_id == col(Concept.id))
        .join(Theme)
        .where(Theme.subject_id == subject_id)
        .order_by(col(Concept.id))
    )
    return SubjectTree(
        themes=[
            ThemeRead(
                id=theme.id,  # ty: ignore[invalid-argument-type]
                title=theme.title,
                icon=await read_icon(theme.icon_path),
            )
            for theme in themes
        ],
        concepts=[
            ConceptNode(
                id=concept.id,  # ty: ignore[invalid-argument-type]
                theme_id=concept.theme_id,
                title=concept.title,
                description=concept.description,
                icon=await read_icon(concept.icon_path),
                from_sources=concept.from_sources,
                parent_ids=parent_ids[concept.id],
                prerequisite_ids=prerequisite_ids[concept.id],
                exercises=exercises,
                exercises_passed=passed,
                completed=completed,
            )
            for concept, exercises, passed, completed in concepts
        ],
    )
