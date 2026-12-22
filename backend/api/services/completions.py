from sqlalchemy import Subquery, and_
from sqlalchemy.dialects.postgresql import distinct_on
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.models import Completion, Concept, Exercise

PASSING_SCORE = 0.8


def last_scores() -> Subquery:
    """The score of the latest attempt of each exercise."""
    return (
        select(Completion.exercise_id, Completion.score)
        .where(col(Completion.exercise_id).is_not(None))
        .ext(distinct_on(col(Completion.exercise_id)))
        .order_by(
            col(Completion.exercise_id),
            col(Completion.completed_at).desc(),
            col(Completion.id).desc(),
        )
        .subquery()
    )


def concept_progress() -> Subquery:
    """The number of exercises and passed exercises of each concept.

    A concept is completed if it has one or more exercises and all are passed. Script
    exercises do not count, because the app cannot run them yet.
    """
    last = last_scores()
    exercises = func.count(col(Exercise.id))
    passed = exercises.filter(last.c.score >= PASSING_SCORE)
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
        .outerjoin(last, last.c.exercise_id == col(Exercise.id))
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
