from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlmodel import col, select

from api.db import SessionDep
from api.models import Concept, Exercise, Lesson, LessonPage
from api.models.exercise import MultipleChoiceQuestion, ScriptExercise
from api.models.lesson import Illustration
from api.services.completions import last_scores
from api.services.references import Reference, load_references
from api.views.ingestions import require

router = APIRouter(prefix="/concepts", tags=["concepts"])


class ConceptDetails(BaseModel):
    id: int
    theme_id: int
    title: str
    description: str
    from_sources: bool
    references: list[Reference]


class LessonPageRead(BaseModel):
    id: int
    text: str
    illustration: Illustration
    references: list[Reference]


class LessonRead(BaseModel):
    id: int
    pages: list[LessonPageRead]


class ExerciseRead(BaseModel):
    """An exercise without its solution."""

    id: int
    difficulty: int
    answer_type: Literal["multiple_choice", "open"]
    text: str
    choices: list[str]
    """The texts of the choices. An attempt uses their indexes in this list."""
    last_score: float | None


@router.get("/{concept_id}")
async def read_concept(session: SessionDep, concept_id: int) -> ConceptDetails:
    await require(session, Concept, concept_id)
    concept = await session.get_one(Concept, concept_id)
    references = await load_references(session, "concept_id", [concept_id])
    return ConceptDetails(
        **concept.model_dump(exclude={"embedding"}),
        references=references.get(concept_id, []),
    )


@router.get("/{concept_id}/lesson")
async def read_lesson(session: SessionDep, concept_id: int) -> LessonRead:
    lesson = (
        await session.exec(select(Lesson).where(Lesson.concept_id == concept_id))
    ).first()
    if lesson is None or lesson.id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lesson not found")
    pages = (
        await session.exec(
            select(LessonPage)
            .where(LessonPage.lesson_id == lesson.id)
            .order_by(col(LessonPage.position))
        )
    ).all()
    references = await load_references(
        session,
        "lesson_page_id",
        [page.id for page in pages if page.id],
    )
    return LessonRead(
        id=lesson.id,
        pages=[
            LessonPageRead(
                id=page.id,
                text=page.text,
                illustration=page.illustration,
                references=references.get(page.id, []),
            )
            for page in pages
            if page.id
        ],
    )


@router.get("/{concept_id}/exercises")
async def list_exercises(session: SessionDep, concept_id: int) -> list[ExerciseRead]:
    """Return the exercises that the app can run, without their solutions."""
    await require(session, Concept, concept_id)
    last = last_scores()
    rows = await session.exec(
        select(Exercise, last.c.score)
        .outerjoin(last, last.c.exercise_id == col(Exercise.id))
        .where(Exercise.concept_id == concept_id)
        .order_by(col(Exercise.difficulty), col(Exercise.id))
    )
    result = []
    for exercise, score in rows:
        if isinstance(exercise.content, ScriptExercise):
            continue
        question = exercise.content.question
        choices = (
            question.choices if isinstance(question, MultipleChoiceQuestion) else ()
        )
        result.append(
            ExerciseRead(
                id=exercise.id,  # ty: ignore[invalid-argument-type]
                difficulty=exercise.difficulty,
                answer_type=question.answer_type,
                text=question.text,
                choices=[choice.text for choice in choices],
                last_score=score,
            )
        )
    return result
