from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime
from sqlmodel import Field, SQLModel

from api.models.types import primary_key


class Completion(SQLModel, table=True):
    """One completion of a concept or a lesson, or one attempt of an exercise."""

    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(concept_id, lesson_id, exercise_id) = 1", name="one_item"
        ),
        CheckConstraint(
            "exercise_id IS NOT NULL OR "
            "(num_nonnulls(score, confidence) = 0 AND NOT dont_know)",
            name="result_only_for_exercise",
        ),
        CheckConstraint(
            "exercise_id IS NULL OR (score IS NOT NULL AND "
            "dont_know = (confidence IS NULL) AND (NOT dont_know OR score = 0))",
            name="exercise_result",
        ),
        CheckConstraint("score BETWEEN 0 AND 1", name="score"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence"),
    )

    id: int | None = primary_key()
    concept_id: int | None = Field(
        default=None, foreign_key="concept.id", ondelete="CASCADE", index=True
    )
    lesson_id: int | None = Field(
        default=None, foreign_key="lesson.id", ondelete="CASCADE", index=True
    )
    exercise_id: int | None = Field(
        default=None, foreign_key="exercise.id", ondelete="CASCADE", index=True
    )
    completed_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_type=DateTime(timezone=True),
    )
    score: float | None = None
    confidence: float | None = None
    dont_know: bool = False
