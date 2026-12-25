from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, StringConstraints
from sqlmodel import col, select

from api.db import SessionDep
from api.models import Concept, Exercise, Lesson, LessonPage
from api.models.exercise import CalculationQuestion, MultipleChoiceQuestion
from api.models.lesson import Illustration
from api.services import content
from api.services.answer_parser import symbol_latex
from api.services.completions import exercise_progress
from api.services.content import ContentState, content_state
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


class ContentStatus(BaseModel):
    state: ContentState
    """none: no lesson. writing: the writer works on the lesson or the exercises. The
    old lesson stays available. failed: a new request tries again."""
    error: str | None
    correcting: bool
    """The request is the correction of a reported error, not a new lesson."""
    new_information: bool
    """The concept changed after the lesson was written."""


class LessonRead(ContentStatus):
    id: int | None
    pages: list[LessonPageRead]
    """Empty if there is no lesson."""


class LessonRequest(BaseModel):
    instruction: str = Field(default="", max_length=500)
    """A wish of the learner for the lesson."""


class LessonReport(BaseModel):
    page_id: int
    """The page on which the learner found the error."""
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    """What is wrong."""


class ConceptReport(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    """What is wrong. Without it, a failed correction continues."""


class SymbolRead(BaseModel):
    name: str
    """What the learner writes."""
    latex: str


class ExerciseRead(BaseModel):
    """An exercise without its solution."""

    id: int
    difficulty: int
    answer_type: Literal["multiple_choice", "open", "calculation"]
    text: str
    choices: list[str]
    """The texts of the choices. An attempt uses their indexes in this list."""
    unit: str
    """Markdown. The learner does not write the unit of a calculation."""
    symbols: list[SymbolRead]
    """The symbols that the learner can use in a formula."""
    variant: int
    """The number of this variant of the exercise. It changes when the text changes."""
    attempts: int
    passed: bool
    """True if one of the attempts passed, also if a later attempt failed."""
    last_attempt_at: datetime | None
    correcting: bool
    """The model examines a reported error."""
    correction_error: str | None
    """The reason why the last correction stopped."""


@router.get("/{concept_id}")
async def read_concept(session: SessionDep, concept_id: int) -> ConceptDetails:
    await require(session, Concept, concept_id)
    concept = await session.get_one(Concept, concept_id)
    references = await load_references(session, "concept_id", [concept_id])
    return ConceptDetails(
        **concept.model_dump(include=set(ConceptDetails.model_fields)),
        references=references.get(concept_id, []),
    )


def status_values(concept: Concept, *, has_lesson: bool) -> dict[str, Any]:
    return {
        "state": content_state(concept, has_lesson=has_lesson),
        "error": concept.content_error,
        "correcting": bool(concept.content_request and concept.content_request.report),
        "new_information": has_lesson and concept.new_information,
    }


@router.get("/{concept_id}/lesson")
async def read_lesson(session: SessionDep, concept_id: int) -> LessonRead:
    await require(session, Concept, concept_id)
    # The lock keeps the pages and their references together during a replacement.
    lesson = (
        await session.exec(
            select(Lesson)
            .where(Lesson.concept_id == concept_id)
            .with_for_update(read=True)
        )
    ).first()
    concept = await session.get_one(Concept, concept_id, populate_existing=True)
    pages = (
        await session.exec(
            select(LessonPage)
            .where(LessonPage.lesson_id == (lesson.id if lesson else None))
            .order_by(col(LessonPage.position))
        )
    ).all()
    references = await load_references(
        session,
        "lesson_page_id",
        [page.id for page in pages if page.id],
    )
    return LessonRead(
        **status_values(concept, has_lesson=lesson is not None),
        id=lesson.id if lesson else None,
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


@router.post(
    "/{concept_id}/lesson",
    status_code=status.HTTP_202_ACCEPTED,
    responses={409: {"description": "The lesson is being written."}},
)
async def write_lesson(
    session: SessionDep, concept_id: int, data: LessonRequest
) -> ContentStatus:
    """Write the lesson in the background, or rewrite it, and add missing exercises.

    The old lesson stays available until the new one is ready. After a failure without
    a new instruction, only the missing part is written.
    """
    await require(session, Concept, concept_id)
    concept = await content.request_lesson(
        session, concept_id, data.instruction.strip()
    )
    has_lesson = await session.exec(
        select(Lesson.id).where(Lesson.concept_id == concept_id)
    )
    result = ContentStatus(
        **status_values(concept, has_lesson=has_lesson.first() is not None)
    )
    content.start(concept_id)
    return result


@router.post(
    "/{concept_id}/lesson/report",
    status_code=status.HTTP_202_ACCEPTED,
    responses={409: {"description": "The lesson changed or is being written."}},
)
async def report_lesson(
    session: SessionDep, concept_id: int, data: LessonReport
) -> ContentStatus:
    """Examine a reported error in the background, and correct the pages that have it.

    The lesson does not change if the sources do not confirm the error.
    """
    await require(session, Concept, concept_id)
    concept = await content.report_lesson(session, concept_id, data.page_id, data.text)
    result = ContentStatus(**status_values(concept, has_lesson=True))
    content.start(concept_id)
    return result


@router.delete("/{concept_id}/new-information", status_code=status.HTTP_204_NO_CONTENT)
async def hide_new_information(session: SessionDep, concept_id: int) -> None:
    """Hide the note about new information until newer information arrives."""
    await require(session, Concept, concept_id)
    concept = await session.get_one(Concept, concept_id)
    concept.new_information = False
    await session.commit()


@router.post(
    "/{concept_id}/report",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        409: {
            "description": "The model works on the concept, the subject has an open "
            "draft, or there is no failed report to continue."
        }
    },
)
async def report_concept(
    session: SessionDep, concept_id: int, data: ConceptReport
) -> None:
    """Examine a reported error in the background, and correct the title, the
    description, the icon or the required concepts.

    The lesson, the exercises and the progress stay. The concept does not change if the
    sources do not confirm the error.
    """
    await require(session, Concept, concept_id)
    await content.report_concept(session, concept_id, data.text)
    content.start_concept_correction(concept_id)


@router.get("/{concept_id}/exercises")
async def list_exercises(session: SessionDep, concept_id: int) -> list[ExerciseRead]:
    """Return the present variants of the exercises, without their solutions."""
    await require(session, Concept, concept_id)
    progress = exercise_progress()
    rows = await session.exec(
        select(
            Exercise,
            progress.c.passed,
            progress.c.last_attempt_at,
            progress.c.attempts,
        )
        .outerjoin(progress, progress.c.exercise_id == col(Exercise.id))
        .where(Exercise.concept_id == concept_id)
        .order_by(col(Exercise.difficulty), col(Exercise.id))
    )
    result = []
    for exercise, passed, last_attempt_at, attempts in rows:
        question = exercise.present_variant
        choices = (
            question.choices if isinstance(question, MultipleChoiceQuestion) else ()
        )
        calculation = question if isinstance(question, CalculationQuestion) else None
        result.append(
            ExerciseRead(
                id=exercise.id,  # ty: ignore[invalid-argument-type]
                difficulty=exercise.difficulty,
                answer_type=question.answer_type,
                text=question.text,
                choices=[choice.text for choice in choices],
                unit=calculation.unit if calculation else "",
                symbols=[
                    SymbolRead(name=name, latex=symbol_latex(name))
                    for name in (calculation.symbols if calculation else ())
                ],
                variant=exercise.variant_number,
                attempts=attempts or 0,
                passed=bool(passed),
                last_attempt_at=last_attempt_at,
                correcting=exercise.report is not None and not exercise.report_error,
                correction_error=exercise.report_error,
            )
        )
    return result
