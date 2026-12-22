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
from api.models import Answer, Concept, Exercise, Subject, Theme
from api.models.exercise import MultipleChoiceQuestion, Question, ScriptExercise
from api.models.types import Fraction
from api.services import content
from api.services.answer_drawings import (
    MAX_SIDE,
    DrawingError,
    read_drawing,
    store_drawing,
)
from api.services.completions import delete_file, record_attempt, record_dont_know
from api.services.llm import InvalidAnswerError
from api.services.references import Reference, load_references
from api.services.scoring import score_answer

router = APIRouter(prefix="/exercises", tags=["exercises"])

MAX_BODY_SIZE = 3 * 1024 * 1024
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

    selected_choices: Annotated[set[int], Field(min_length=1)] | None = None
    text: AnswerText | None = None
    drawing: Annotated[
        Base64Bytes | None,
        Field(
            description="A PNG image in base64, without a `data:` prefix. Each side "
            f"has a maximum of {MAX_SIDE} pixels. Draw dark lines, also in dark mode: "
            "the scorer sees the drawing on a white background. An empty drawing does "
            "not count as an answer."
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
        404: {"description": "The exercise does not exist, or it cannot run."},
        413: {"description": "The request is larger than 3 MiB."},
        502: {"description": "The LLM gave no valid score."},
        503: {"description": "The LLM is not available."},
    },
)
async def create_attempt(
    session: SessionDep, exercise_id: int, data: AttemptInput
) -> AttemptResult:
    """Score an answer and save it. If the scoring fails, nothing is saved."""
    row = (
        await session.exec(
            select(Exercise, Subject)
            .join(Concept)
            .join(Theme)
            .join(Subject)
            .where(Exercise.id == exercise_id)
        )
    ).first()
    if row is None or isinstance(row[0].content, ScriptExercise):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    question, language = row[0].content.question, row[1].language
    references = (await load_references(session, "exercise_id", [exercise_id])).get(
        exercise_id, []
    )

    if data.dont_know:
        await record_dont_know(session, exercise_id)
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
        answer = Answer(selected_choices=tuple(sorted(data.selected_choices)))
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
        drawing_path = await store_drawing(drawing) if drawing else None
        answer = Answer(text=data.text, drawing_path=drawing_path)

    try:
        await record_attempt(
            session, exercise_id, score=score, confidence=data.confidence, answer=answer
        )
    except BaseException:
        if answer.drawing_path:
            await delete_file(answer.drawing_path)
        raise
    return AttemptResult(
        score=score, feedback=feedback, solution=question, references=references
    )


@router.post(
    "/{exercise_id}/report",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        404: {"description": "The exercise does not exist, or it cannot run."},
        409: {"description": "The model already corrects the exercise."},
    },
)
async def report_exercise(
    session: SessionDep, exercise_id: int, data: ExerciseReport
) -> None:
    """Examine a reported error in the background.

    A corrected exercise replaces this one and its attempts. The exercise does not
    change if the sources do not confirm the error, or if the correction fails.
    """
    exercise = await session.get(Exercise, exercise_id)
    if exercise is None or isinstance(exercise.content, ScriptExercise):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    await content.report_exercise(session, exercise_id, data.text.strip())
    content.start_correction(exercise_id)
