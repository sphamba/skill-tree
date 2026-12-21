import asyncio
import logging

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.models import Answer, Completion

logger = logging.getLogger(__name__)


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
