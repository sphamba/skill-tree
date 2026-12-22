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


AnswerForm = Literal["any", "expanded", "factored", "simplified"]


class CalculationQuestion(Content):
    """The answer is one number or formula. Only a script makes this question."""

    answer_type: Literal["calculation"] = "calculation"
    text: Text
    solution: Text
    """In the notation of the learner, for example `3/4` or `2x^2`."""
    solution_latex: Text
    tolerance: Annotated[float, ContentField(ge=0, le=0.1)]
    """The accepted error as a part of the solution. An exact solution has 0."""
    unit: Annotated[str, ContentField(max_length=50)]
    """Markdown, or an empty text."""
    symbols: tuple[str, ...]
    """The names that a formula can contain. A number has none."""
    form: AnswerForm
    explanation: Text
    """The steps to the solution."""


Question = Annotated[
    MultipleChoiceQuestion | OpenQuestion | CalculationQuestion,
    ContentField(discriminator="answer_type"),
]


class Exercise(SQLModel, table=True):
    __table_args__ = (CheckConstraint("difficulty BETWEEN 1 AND 5", name="difficulty"),)
    __mapper_args__ = {"eager_defaults": True}

    id: int | None = primary_key()
    concept_id: int = Field(foreign_key="concept.id", ondelete="CASCADE", index=True)
    difficulty: int
    question: Question = Field(sa_type=ValidatedJSON(Question))
    """The first variant. Only a correction changes it."""
    script: str | None = None
    """The Python script that makes the variants. Without it, an LLM makes them."""
    variant: Question | None = Field(default=None, sa_type=ValidatedJSON(Question))
    """The present variant, or None if this is the first one."""
    previous_variant: Question | None = Field(
        default=None, sa_type=ValidatedJSON(Question)
    )
    """The variant before, because the learner can still read it."""
    variant_number: int = 0
    """The number of the present variant. The previous one has the number before it."""
    report: str | None = None
    """What the learner reported as wrong, until a correction is ready. The text can be
    empty."""
    report_error: str | None = None
    """The reason why the correction stopped. It continues when this is empty."""
    answer_type: str | None = Field(
        default=None,
        nullable=False,
        sa_column_args=[Computed("question ->> 'answer_type'", persisted=True)],
    )

    @property
    def present_variant(self) -> Question:
        return self.variant or self.question

    def show(self, variant: Question) -> None:
        self.previous_variant = self.present_variant
        self.variant = variant
        self.variant_number += 1
