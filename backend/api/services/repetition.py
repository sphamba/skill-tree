from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from statistics import fmean

from fsrs import Card, Rating, Scheduler
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.models import Completion, Exercise
from api.services.completions import PASSING_SCORE

SESSION_GAP = timedelta(hours=1)

SCHEDULER = Scheduler(
    desired_retention=0.9,
    learning_steps=(),
    relearning_steps=(),
    enable_fuzzing=False,
)


def _day(value: date) -> datetime:
    """FSRS counts full days between UTC times, so each date is a UTC midnight."""
    return datetime.combine(value, time(), UTC)


def _sessions(attempts: Iterable[Completion]) -> list[list[Completion]]:
    sessions: list[list[Completion]] = []
    for attempt in attempts:
        if (
            sessions
            and attempt.completed_at - sessions[-1][-1].completed_at < SESSION_GAP
        ):
            sessions[-1].append(attempt)
        else:
            sessions.append([attempt])
    return sessions


def _grade(session: list[Completion]) -> Rating:
    """The learner sees the solution after the first try, so only this try counts."""
    first: dict[int | None, Completion] = {}
    for attempt in session:
        first.setdefault(attempt.exercise_id, attempt)
    score = fmean(attempt.score or 0 for attempt in first.values())
    if score < 0.5:
        return Rating.Again
    confidences = [
        attempt.confidence
        for attempt in first.values()
        if attempt.confidence is not None
    ]
    if score < PASSING_SCORE or fmean(confidences) < 0.5:
        return Rating.Hard
    return Rating.Good


def memory(attempts: Iterable[Completion]) -> Card:
    """The memory of a concept after these attempts, from the oldest to the newest."""
    card = Card(card_id=0)
    for session in _sessions(attempts):
        # Without an argument, astimezone() uses the time zone of the computer.
        day = session[-1].completed_at.astimezone().date()
        card, _ = SCHEDULER.review_card(card, _grade(session), _day(day))
    return card


async def concepts_to_strengthen(
    session: AsyncSession, completed: Sequence[int], today: date
) -> list[int]:
    """The completed concepts that are due, with the lowest probability of recall
    first."""
    attempts = defaultdict(list)
    for concept_id, attempt in await session.exec(
        select(Exercise.concept_id, Completion)
        .join(Completion)
        .where(col(Exercise.concept_id).in_(completed))
        .order_by(col(Completion.completed_at), col(Completion.id))
    ):
        attempts[concept_id].append(attempt)
    now = _day(today)
    due = []
    for concept_id, own in attempts.items():
        card = memory(own)
        if card.due <= now:
            recall = SCHEDULER.get_card_retrievability(card, now)
            due.append((recall, concept_id))
    return [concept_id for _, concept_id in sorted(due)]
