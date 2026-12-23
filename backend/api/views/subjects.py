from collections import defaultdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import defer
from sqlmodel import SQLModel, col, func, select

from api.db import SessionDep
from api.models import (
    Concept,
    ConceptParent,
    ConceptPrerequisite,
    Lesson,
    LessonPage,
    Subject,
    SubjectSource,
    Theme,
)
from api.models.types import ShortText
from api.services import subjects as service
from api.services.completions import concept_progress
from api.services.content import ContentState, content_state
from api.services.icons import read_icon
from api.services.repetition import concepts_to_strengthen
from api.views.ingestions import require

router = APIRouter(prefix="/subjects", tags=["subjects"])


class SubjectInput(SQLModel):
    title: ShortText
    description: Annotated[str, Field(max_length=2000)] = ""
    language: ShortText = "English"


class ThemeRead(BaseModel):
    id: int
    title: str
    icon: str | None
    """A safe SVG. Its colors are CSS variables, for example --drawing-line."""


class ThemeProgress(ThemeRead):
    concepts: int
    """A concept that no source explains counts only if it has exercises."""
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
    content_state: ContentState
    lesson_pages: int
    """0 if there is no lesson."""
    new_information: bool
    """The concept changed after the lesson was written."""
    correcting: bool
    """The model examines a report about the concept."""
    correction_error: str | None
    """The reason why the last correction stopped."""


class SubjectTree(BaseModel):
    themes: list[ThemeRead]
    concepts: list[ConceptNode]
    to_strengthen: list[int]
    """The ids of the completed concepts to repeat now. The first one is the concept
    that the learner most probably forgot."""


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_subject(session: SessionDep, data: SubjectInput) -> Subject:
    subject = Subject.model_validate(data)
    session.add(subject)
    await session.commit()
    return subject


@router.put("/{subject_id}")
async def change_subject(
    session: SessionDep, subject_id: int, data: SubjectInput
) -> Subject:
    """Change the details. A new language applies only to new texts."""
    await require(session, Subject, subject_id)
    subject = await session.get_one(Subject, subject_id)
    subject.sqlmodel_update(data)
    await session.commit()
    return subject


@router.delete("/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_subject(session: SessionDep, subject_id: int) -> None:
    """Delete the subject with its themes, concepts, lessons, exercises and progress.
    The documents stay in the library."""
    await require(session, Subject, subject_id)
    await service.delete_subject(session, subject_id)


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
            func.count(col(Concept.id)).filter(
                or_(col(Concept.from_sources), progress.c.exercises > 0)
            ),
            func.count(col(Concept.id)).filter(progress.c.completed),
        )
        .outerjoin(Concept)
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
    lesson_pages = dict(
        (
            await session.exec(
                select(Lesson.concept_id, func.count())
                .join(LessonPage)
                .join(Concept)
                .join(Theme)
                .where(Theme.subject_id == subject_id)
                .group_by(col(Lesson.concept_id))
            )
        ).all()
    )
    concepts = (
        await session.exec(
            select(
                Concept,
                progress.c.exercises,
                progress.c.passed,
                progress.c.completed,
            )
            .options(defer(Concept.embedding))  # ty: ignore[invalid-argument-type]
            .join(progress, progress.c.concept_id == col(Concept.id))
            .join(Theme)
            .where(Theme.subject_id == subject_id)
            .order_by(col(Concept.id))
        )
    ).all()
    completed_ids = [
        concept.id for concept, *_, completed in concepts if completed and concept.id
    ]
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
                content_state=content_state(
                    concept, has_lesson=concept.id in lesson_pages
                ),
                lesson_pages=lesson_pages.get(concept.id, 0),
                new_information=concept.new_information and concept.id in lesson_pages,
                correcting=concept.report is not None and not concept.report_error,
                correction_error=concept.report_error,
            )
            for concept, exercises, passed, completed in concepts
        ],
        to_strengthen=await concepts_to_strengthen(
            session, completed_ids, date.today()
        ),
    )
