from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import (
    Base64Bytes,
    BaseModel,
    Field,
    StringConstraints,
    model_validator,
)
from sqlmodel import select

from api.db import SessionDep
from api.models import Concept, Exercise, Subject, Theme
from api.models.exercise import MultipleChoiceQuestion, Question
from api.models.types import Fraction
from api.services import content
from api.services.answer_drawings import MAX_SIDE, DrawingError, read_drawing
from api.services.completions import record_attempt, record_dont_know
from api.services.llm import InvalidAnswerError
from api.services.references import Reference, load_references
from api.services.scoring import score_answer
from api.services.variants import lock_try

router = APIRouter(prefix="/exercises", tags=["exercises"])

MAX_BODY_SIZE = 1024 * 1024
NOT_FOUND = "This exercise does not exist. It was possibly deleted or replaced."

# PostgreSQL cannot store the character U+0000.
AnswerText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=10_000, pattern=r"^[^\x00]*$"
    ),
]


class AttemptInput(BaseModel):
    """Selected choices, "I don't know", or a text and/or a drawing."""

    variant: int
    """The number of the variant that the learner saw."""
    attempts: int
    """The number of attempts of the exercise that the learner saw. Thus, the API can
    refuse a second attempt of a double click."""
    selected_choices: Annotated[set[int], Field(min_length=1)] | None = None
    text: AnswerText | None = None
    drawing: Annotated[
        Base64Bytes | None,
        Field(
            description="A WebP or PNG image in base64, without a `data:` prefix. Each "
            f"side has a maximum of {MAX_SIDE} pixels. Draw dark lines, also in dark "
            "mode: the scorer sees the drawing on a white background. An empty drawing "
            "does not count as an answer."
        ),
    ] = None
    dont_know: bool = False
    confidence: Fraction = 1
    """Not used with "I don't know"."""

    @model_validator(mode="after")
    def check_one_answer(self) -> AttemptInput:
        is_open = self.text is not None or self.drawing is not None
        if (self.selected_choices is not None) + is_open + self.dont_know != 1:
            raise ValueError(
                "Give selected_choices, dont_know, or a text and/or a drawing."
            )
        return self


class ExerciseReport(BaseModel):
    variant: int
    """The number of the variant that the learner saw."""
    text: str = Field(default="", max_length=500)
    """What is wrong."""


class AttemptResult(BaseModel):
    score: float
    feedback: str | None
    """Only for an open answer."""
    solution: Question
    references: list[Reference]
    """The source passages of the exercise."""


@router.post(
    "/{exercise_id}/attempts",
    status_code=status.HTTP_201_CREATED,
    max_body_size=MAX_BODY_SIZE,
    responses={
        404: {"description": "The exercise does not exist."},
        409: {"description": "The variant is too old, or it has a newer attempt."},
        413: {"description": "The request is larger than 1 MiB."},
        502: {"description": "The LLM gave no valid score."},
        503: {"description": "The LLM is not available."},
    },
)
async def create_attempt(
    session: SessionDep, exercise_id: int, data: AttemptInput
) -> AttemptResult:
    """Score an answer to a variant and save the score, but not the answer. Then make
    the next variant in the background."""
    language = (
        await session.exec(
            select(Subject.language)
            .select_from(Exercise)
            .join(Concept)
            .join(Theme)
            .join(Subject)
            .where(Exercise.id == exercise_id)
        )
    ).first()
    if language is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    seen = {"variant": data.variant, "attempts": data.attempts}
    question = await lock_try(session, exercise_id, **seen)
    references = (await load_references(session, "exercise_id", [exercise_id])).get(
        exercise_id, []
    )

    if data.dont_know:
        await record_dont_know(session, exercise_id)
        content.start_variant(exercise_id)
        return AttemptResult(
            score=0, feedback=None, solution=question, references=references
        )

    if isinstance(question, MultipleChoiceQuestion):
        if data.selected_choices is None:
            raise HTTPException(422, "This question needs selected_choices.")
        if not data.selected_choices <= set(range(len(question.choices))):
            raise HTTPException(422, "A selected choice does not exist.")
        correct = {i for i, choice in enumerate(question.choices) if choice.correct}
        score, feedback = float(data.selected_choices == correct), None
    else:
        if data.selected_choices is not None:
            raise HTTPException(422, "This question needs a text or a drawing.")
        # The LLM call can be long. This ends the transaction and frees the connection.
        await session.commit()
        try:
            drawing = data.drawing and await read_drawing(data.drawing)
        except DrawingError as error:
            raise HTTPException(422, str(error)) from error
        if data.text is None and not drawing:
            raise HTTPException(422, "The drawing is empty.")
        try:
            result = await score_answer(question, data.text, drawing, language)
        except InvalidAnswerError as error:
            raise HTTPException(502, "The LLM gave no valid score.") from error
        score, feedback = result.score, result.feedback
        await lock_try(session, exercise_id, **seen)

    await record_attempt(session, exercise_id, score=score, confidence=data.confidence)
    content.start_variant(exercise_id)
    return AttemptResult(
        score=score, feedback=feedback, solution=question, references=references
    )


@router.post(
    "/{exercise_id}/report",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        404: {"description": "The exercise does not exist."},
        409: {"description": "The model already corrects it, or it changed."},
    },
)
async def report_exercise(
    session: SessionDep, exercise_id: int, data: ExerciseReport
) -> None:
    """Examine a reported error in the background.

    The correction keeps the exercise and its attempts, and gives a new variant. The
    exercise does not change if the sources do not confirm the error, or if the
    correction fails.
    """
    if await session.get(Exercise, exercise_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    await content.report_exercise(session, exercise_id, data.variant, data.text.strip())
    content.start_correction(exercise_id)
