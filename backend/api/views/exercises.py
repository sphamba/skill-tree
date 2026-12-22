from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlmodel import select

from api.db import SessionDep
from api.models import Answer, Concept, Exercise, Subject, Theme
from api.models.exercise import MultipleChoiceQuestion, Question, ScriptExercise
from api.models.types import Fraction
from api.services.completions import record_attempt, record_dont_know
from api.services.llm import InvalidAnswerError
from api.services.references import Reference, load_references
from api.services.scoring import score_text

router = APIRouter(prefix="/exercises", tags=["exercises"])

# PostgreSQL cannot store the character U+0000.
AnswerText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=10_000, pattern=r"^[^\x00]*$"
    ),
]


class AttemptInput(BaseModel):
    """Selected choices, a text, or "I don't know"."""

    selected_choices: Annotated[set[int], Field(min_length=1)] | None = None
    text: AnswerText | None = None
    dont_know: bool = False
    confidence: Fraction = 1
    """Not used with "I don't know"."""

    @model_validator(mode="after")
    def check_one_answer(self) -> AttemptInput:
        given = (self.selected_choices is not None, self.text is not None)
        if sum((*given, self.dont_know)) != 1:
            raise ValueError("Give selected_choices, text or dont_know.")
        return self


class AttemptResult(BaseModel):
    score: float
    feedback: str | None
    """Only for a text."""
    solution: Question
    references: list[Reference]
    """The source passages of the exercise."""


@router.post(
    "/{exercise_id}/attempts",
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "The exercise does not exist, or it cannot run."},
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
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exercise not found")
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
        if data.text is None:
            raise HTTPException(422, "This question needs a text.")
        # The LLM call can be long. This ends the transaction and frees the connection.
        await session.commit()
        try:
            result = await score_text(question, data.text, language)
        except InvalidAnswerError as error:
            raise HTTPException(502, "The LLM gave no valid score.") from error
        score, feedback = result.score, result.feedback
        answer = Answer(text=data.text)

    await record_attempt(
        session, exercise_id, score=score, confidence=data.confidence, answer=answer
    )
    return AttemptResult(
        score=score, feedback=feedback, solution=question, references=references
    )
