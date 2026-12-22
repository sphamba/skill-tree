from typing import Annotated, Literal

from pydantic import Field as ContentField
from pydantic import field_validator
from sqlalchemy import CheckConstraint, Computed
from sqlmodel import Field, SQLModel

from api.models.types import Content, Text, ValidatedJSON, primary_key


class Choice(Content):
    text: Text
    correct: bool
    explanation: str | None = None


class MultipleChoiceQuestion(Content):
    answer_type: Literal["multiple_choice"] = "multiple_choice"
    text: Text
    choices: Annotated[tuple[Choice, ...], ContentField(min_length=2)]

    @field_validator("choices")
    @classmethod
    def check_correct_choice(cls, choices: tuple[Choice, ...]) -> tuple[Choice, ...]:
        if not any(choice.correct for choice in choices):
            raise ValueError("One or more choices must be correct.")
        return choices


class OpenQuestion(Content):
    answer_type: Literal["open"] = "open"
    text: Text
    reference_answer: Text


Question = Annotated[
    MultipleChoiceQuestion | OpenQuestion, ContentField(discriminator="answer_type")
]


class FixedExercise(Content):
    origin: Literal["fixed"] = "fixed"
    question: Question


class ScriptExercise(Content):
    """The Python script makes a new question for each attempt."""

    origin: Literal["script"] = "script"
    answer_type: Literal["multiple_choice", "open"]
    script: Text


class PromptExercise(Content):
    """An LLM makes a new question from the prompt. Without an LLM, the app uses the
    computed question."""

    origin: Literal["prompt"] = "prompt"
    prompt: Text
    question: Question


ExerciseContent = Annotated[
    FixedExercise | ScriptExercise | PromptExercise,
    ContentField(discriminator="origin"),
]


class Exercise(SQLModel, table=True):
    __table_args__ = (CheckConstraint("difficulty BETWEEN 1 AND 5", name="difficulty"),)
    __mapper_args__ = {"eager_defaults": True}

    id: int | None = primary_key()
    concept_id: int = Field(foreign_key="concept.id", ondelete="CASCADE", index=True)
    difficulty: int
    content: ExerciseContent = Field(sa_type=ValidatedJSON(ExerciseContent))
    report: str | None = None
    """What the learner reported as wrong, until a correction is ready. The text can be
    empty."""
    report_error: str | None = None
    """The reason why the correction stopped. It continues when this is empty."""
    origin: str | None = Field(
        default=None,
        nullable=False,
        sa_column_args=[Computed("content ->> 'origin'", persisted=True)],
    )
    answer_type: str | None = Field(
        default=None,
        nullable=False,
        sa_column_args=[
            Computed(
                "coalesce(content ->> 'answer_type', "
                "content -> 'question' ->> 'answer_type')",
                persisted=True,
            )
        ],
    )
