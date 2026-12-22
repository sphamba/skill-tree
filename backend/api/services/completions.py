from sqlalchemy import Subquery, and_
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.models import Completion, Concept, Exercise

PASSING_SCORE = 0.8


def exercise_progress() -> Subquery:
    """The result of the exercises that have attempts.

    One attempt with a sufficient score is enough. Thus, a completed concept stays
    completed when the learner fails an exercise later.
    """
    return (
        select(
            Completion.exercise_id,
            func.bool_or(col(Completion.score) >= PASSING_SCORE).label("passed"),
            func.max(Completion.completed_at).label("last_attempt_at"),
        )
        .where(col(Completion.exercise_id).is_not(None))
        .group_by(col(Completion.exercise_id))
        .subquery()
    )


def concept_progress() -> Subquery:
    """The number of exercises and passed exercises of each concept.

    A concept is completed if it has one or more exercises and all are passed. Script
    exercises do not count, because the app cannot run them yet.
    """
    progress = exercise_progress()
    exercises = func.count(col(Exercise.id))
    passed = exercises.filter(progress.c.passed)
    return (
        select(
            col(Concept.id).label("concept_id"),
            exercises.label("exercises"),
            passed.label("passed"),
            and_(exercises > 0, exercises == passed).label("completed"),
        )
        .select_from(Concept)
        .outerjoin(
            Exercise,
            and_(
                col(Exercise.concept_id) == col(Concept.id),
                col(Exercise.origin) != "script",
            ),
        )
        .outerjoin(progress, progress.c.exercise_id == col(Exercise.id))
        .group_by(col(Concept.id))
        .subquery()
    )


async def record_attempt(
    session: AsyncSession, exercise_id: int, *, score: float, confidence: float = 1.0
) -> Completion:
    """Add an attempt and commit."""
    attempt = Completion(exercise_id=exercise_id, score=score, confidence=confidence)
    session.add(attempt)
    await session.commit()
    return attempt


async def record_dont_know(session: AsyncSession, exercise_id: int) -> Completion:
    """Add an attempt without an answer and commit."""
    attempt = Completion(exercise_id=exercise_id, score=0, dont_know=True)
    session.add(attempt)
    await session.commit()
    return attempt
