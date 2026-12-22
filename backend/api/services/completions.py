import asyncio
import logging

from sqlalchemy import Subquery, and_
from sqlalchemy.dialects.postgresql import distinct_on
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.models import Answer, Completion, Concept, Exercise

logger = logging.getLogger(__name__)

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
    session: AsyncSession,
    exercise_id: int,
    *,
    score: float,
    confidence: float = 1.0,
    answer: Answer | None = None,
) -> Completion:
    """Add an attempt and commit."""
    attempt = Completion(
        exercise_id=exercise_id, score=score, confidence=confidence, answer=answer
    )
    return await _save_attempt(session, attempt)


async def record_dont_know(session: AsyncSession, exercise_id: int) -> Completion:
    """Add an attempt without an answer and commit."""
    attempt = Completion(exercise_id=exercise_id, score=0, dont_know=True)
    return await _save_attempt(session, attempt)


async def _save_attempt(session: AsyncSession, attempt: Completion) -> Completion:
    """Only the latest attempt of an exercise keeps its answer and drawing."""
    # Two attempts at the same time must not both keep their answer.
    await session.exec(
        select(Exercise.id).where(Exercise.id == attempt.exercise_id).with_for_update()
    )
    drawing_paths = set()
    previous_attempts = await session.exec(
        select(Completion).where(
            Completion.exercise_id == attempt.exercise_id,
            col(Completion.answer).is_not(None),
        )
    )
    for previous in previous_attempts:
        if previous.answer and previous.answer.drawing_path:
            drawing_paths.add(previous.answer.drawing_path)
        previous.answer = None
    # The unique index permits one answer, so the old answer must go first.
    await session.flush()
    session.add(attempt)
    await session.commit()

    if attempt.answer:
        drawing_paths.discard(attempt.answer.drawing_path)
    for path in drawing_paths:
        await _delete_file(path)
    return attempt


async def _delete_file(stored_path: str) -> None:
    path = get_settings().storage_dir / stored_path
    try:
        await asyncio.to_thread(path.unlink, missing_ok=True)
    except OSError:
        logger.exception("Cannot delete the file %s", path)
