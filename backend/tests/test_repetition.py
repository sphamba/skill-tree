import time
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta

import pytest
from fsrs import Rating
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from api.models import Completion, Concept, Exercise, Subject, Theme
from api.models.exercise import FixedExercise, OpenQuestion
from api.services.repetition import _grade, memory
from api.views.subjects import read_tree

START = datetime(2026, 3, 2, 18, tzinfo=UTC)
GOOD = [(1, 1.0, 1.0), (2, 1.0, 1.0)]
FAILED = [(1, 0.0, None), (2, 0.0, 1.0), (1, 1.0, 1.0), (2, 1.0, 1.0)]

type Tries = Sequence[tuple[int, float, float | None]]


@pytest.fixture(autouse=True)
def time_zone(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    with monkeypatch.context() as patch:
        patch.setenv("TZ", "Europe/Zurich")
        time.tzset()
        yield
    time.tzset()


def tries(start: datetime, values: Tries) -> list[Completion]:
    """One attempt each ten minutes."""
    return [
        Completion(
            exercise_id=exercise_id,
            score=score,
            confidence=confidence,
            dont_know=confidence is None,
            completed_at=start + index * timedelta(minutes=10),
        )
        for index, (exercise_id, score, confidence) in enumerate(values)
    ]


def due(attempts: list[Completion]) -> date:
    return memory(attempts).due.date()


@pytest.mark.parametrize(
    ("sessions", "intervals"),
    [
        ([GOOD] * 4, [2, 11, 46, 163]),
        ([GOOD, GOOD, GOOD, FAILED, GOOD, GOOD], [2, 11, 46, 3, 8, 19]),
        ([FAILED, GOOD, GOOD], [1, 2, 6]),
    ],
)
def test_intervals_of_sessions_on_time(
    sessions: list[Tries], intervals: list[int]
) -> None:
    attempts: list[Completion] = []
    start = START
    found = []
    for values in sessions:
        attempts += tries(start, values)
        interval = due(attempts) - start.date()
        found.append(interval.days)
        start += interval
    assert found == intervals


@pytest.mark.parametrize(
    ("values", "grade"),
    [
        (GOOD, Rating.Good),
        ([(1, 0.8, 0.5)], Rating.Good),
        ([(1, 1.0, 0.4), (2, 1.0, 0.5)], Rating.Hard),
        ([(1, 0.79, 1.0)], Rating.Hard),
        ([(1, 0.0, None), (2, 1.0, 1.0)], Rating.Hard),
        ([(1, 0.49, 1.0)], Rating.Again),
        ([(1, 0.0, None)], Rating.Again),
        (FAILED, Rating.Again),
    ],
)
def test_grade_uses_the_first_tries(values: Tries, grade: Rating) -> None:
    assert _grade(tries(START, values)) == grade


def test_an_hour_without_attempts_starts_a_new_session() -> None:
    first = tries(START, FAILED)
    end = first[-1].completed_at
    near = tries(end + timedelta(minutes=59), GOOD)
    far = tries(end + timedelta(minutes=60), GOOD)
    # The solutions are known in the same session, so the tries do not count.
    assert memory(first + near).stability == memory(first).stability
    assert (memory(first + far).stability or 0) > (memory(first).stability or 0)


def test_a_day_is_a_day_of_the_local_time_zone() -> None:
    # In Zurich, 23:30 UTC is 00:30 on the next day.
    late = datetime(2026, 3, 2, 22, 30, tzinfo=UTC)
    assert due(tries(late, GOOD[:1])) == date(2026, 3, 4)
    assert due(tries(late + timedelta(hours=1), GOOD[:1])) == date(2026, 3, 5)


def test_early_practice_moves_the_date() -> None:
    attempts = tries(START, GOOD) + tries(START + timedelta(days=2), GOOD)
    assert due(attempts) == date(2026, 3, 15)
    attempts += tries(START + timedelta(days=5), GOOD)
    assert due(attempts) > date(2026, 3, 20)


@pytest.mark.anyio
async def test_due_concepts_have_the_most_urgent_first(session: AsyncSession) -> None:
    async def save[T: SQLModel](row: T) -> int:
        session.add(row)
        await session.flush()
        key = getattr(row, "id", None)
        assert isinstance(key, int)
        return key

    subject = await save(Subject(title="Numbers"))
    theme = await save(Theme(subject_id=subject, title="Theme"))
    now = datetime.now(UTC)
    exercises: list[int] = []

    async def add_concept(*days: float, score: float = 1) -> int:
        """Two exercises, with a session the given numbers of days ago."""
        concept = await save(Concept(theme_id=theme, title="C", description=""))
        question = OpenQuestion(text="1 + 1?", reference_answer="2")
        for _ in range(2):
            exercise = Exercise(
                concept_id=concept,
                difficulty=1,
                content=FixedExercise(question=question),
            )
            exercises.append(await save(exercise))
        for ago in days:
            start = now - timedelta(days=ago)
            values: Tries = [(exercises[-2], 1, 1), (exercises[-1], score, 1)]
            session.add_all(tries(start, values))
        return concept

    async def to_strengthen() -> list[int]:
        await session.flush()
        return (await read_tree(session, subject)).to_strengthen

    old = await add_concept(3)
    oldest = await add_concept(400)
    replaced = await session.get_one(Exercise, exercises[-1])
    await add_concept(1)
    await add_concept(40, 38, 27)
    failed = await add_concept(40, 38, 27)
    session.add_all(tries(now - timedelta(days=10), [(exercises[-1], 0, None)]))
    await add_concept(400, score=0.5)
    await add_concept()
    assert await to_strengthen() == [oldest, failed, old]

    await session.delete(replaced)
    new = Exercise(concept_id=oldest, difficulty=1, content=replaced.content)
    await save(new)
    assert await to_strengthen() == [failed, old]
    session.add_all(tries(now, [(new.id or 0, 1, 1)]))
    assert await to_strengthen() == [failed, old]
    assert (await read_tree(session, subject)).concepts[1].completed
