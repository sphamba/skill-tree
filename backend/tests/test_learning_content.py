import asyncio
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError, StatementError
from sqlmodel import SQLModel, col, delete, func, insert, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.db import get_engine
from api.models import (
    Answer,
    Completion,
    Concept,
    ConceptParent,
    ConceptPrerequisite,
    Exercise,
    Lesson,
    LessonPage,
    Source,
    SourceImage,
    SourcePart,
    SourceReference,
    Subject,
    SubjectSource,
    Theme,
)
from api.models.exercise import (
    Choice,
    FixedExercise,
    MultipleChoiceQuestion,
    OpenQuestion,
    PromptExercise,
    ScriptExercise,
)
from api.models.lesson import EquationIllustration, ImageIllustration
from api.models.source import SourceKind, TextBox
from api.models.types import EMBEDDING_DIMENSIONS, Box
from api.services.completions import record_attempt, record_dont_know
from api.services.concepts import CycleError, add_requirement

pytestmark = pytest.mark.anyio

OPEN = OpenQuestion(text="What is 1 + 1?", reference_answer="2")
CHOICE = MultipleChoiceQuestion(
    text="1 + 1 = ?",
    choices=(Choice(text="2", correct=True), Choice(text="3", correct=False)),
)
BOX = Box(left=0.1, top=0.1, right=0.9, bottom=0.2)


async def save[T: SQLModel](session: AsyncSession, row: T) -> T:
    session.add(row)
    await session.flush()
    return row


def key(row: SQLModel) -> int:
    value = getattr(row, "id")  # noqa: B009
    assert isinstance(value, int)
    return value


async def assert_refused(session: AsyncSession, row: SQLModel, constraint: str) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        async with session.begin_nested():
            await save(session, row)


async def count(session: AsyncSession, table: type[SQLModel]) -> int:
    return (await session.exec(select(func.count()).select_from(table))).one()


async def make_theme(session: AsyncSession, subject: Subject | None = None) -> Theme:
    subject = subject or await save(session, Subject(title="Mathematics"))
    return await save(session, Theme(subject_id=key(subject), title="Theme"))


async def make_concept(session: AsyncSession, theme: Theme | None = None) -> Concept:
    theme = theme or await make_theme(session)
    return await save(
        session, Concept(theme_id=key(theme), title="Concept", description="Text")
    )


async def make_exercise(session: AsyncSession) -> Exercise:
    concept = await make_concept(session)
    return await save(
        session,
        Exercise(
            concept_id=key(concept), difficulty=1, content=FixedExercise(question=OPEN)
        ),
    )


async def make_part(session: AsyncSession) -> SourcePart:
    source = await save(
        session,
        Source(
            title="Book",
            kind=SourceKind.DOCUMENT,
            file_path="sources/book.pdf",
            media_type="application/pdf",
            sha256="0" * 64,
        ),
    )
    return await save(
        session,
        SourcePart(
            source_id=key(source),
            page_number=1,
            text="One and one make two.",
            image_path="pages/1.png",
            text_boxes=[TextBox(start=0, end=21, box=BOX)],
            embedding=[0.5] * EMBEDDING_DIMENSIONS,
        ),
    )


async def test_requirement_kind_comes_from_themes(session: AsyncSession) -> None:
    theme = await make_theme(session)
    subject = await session.get_one(Subject, theme.subject_id)
    other_theme = await make_theme(session, subject)
    concept, parent = [await make_concept(session, theme) for _ in range(2)]
    prerequisite = await make_concept(session, other_theme)

    link = await add_requirement(session, key(concept), key(parent))
    assert isinstance(link, ConceptParent)
    link = await add_requirement(session, key(concept), key(prerequisite))
    assert isinstance(link, ConceptPrerequisite)


async def test_cycle_through_two_themes_is_refused(session: AsyncSession) -> None:
    theme = await make_theme(session)
    subject = await session.get_one(Subject, theme.subject_id)
    first, second = [await make_concept(session, theme) for _ in range(2)]
    other = await make_concept(session, await make_theme(session, subject))
    await add_requirement(session, key(second), key(first))
    await add_requirement(session, key(other), key(second))

    for concept, required in [(first, other), (first, second), (first, first)]:
        with pytest.raises(CycleError):
            await add_requirement(session, key(concept), key(required))
    await add_requirement(session, key(other), key(first))


async def test_diamond_is_permitted(session: AsyncSession) -> None:
    theme = await make_theme(session)
    subject = await session.get_one(Subject, theme.subject_id)
    top, left, bottom = [await make_concept(session, theme) for _ in range(3)]
    right = await make_concept(session, await make_theme(session, subject))
    for concept, required in [(left, top), (right, top), (bottom, left)]:
        await add_requirement(session, key(concept), key(required))
    await add_requirement(session, key(bottom), key(right))
    with pytest.raises(CycleError):
        await add_requirement(session, key(top), key(bottom))


async def test_database_refuses_cycle_in_one_statement(session: AsyncSession) -> None:
    theme = await make_theme(session)
    ids = [key(await make_concept(session, theme)) for _ in range(3)]
    links = [
        {"concept_id": concept, "parent_id": parent, "theme_id": key(theme)}
        for concept, parent in zip(ids, ids[1:] + ids[:1], strict=True)
    ]
    with pytest.raises(IntegrityError, match="cycle"):
        async with session.begin_nested():
            await session.exec(insert(ConceptParent).values(links))
    await session.exec(insert(ConceptParent).values(links[:2]))
    with pytest.raises(IntegrityError, match="cycle"):
        async with session.begin_nested():
            await session.exec(
                update(ConceptParent)
                .where(col(ConceptParent.concept_id) == ids[1])
                .values(parent_id=ids[0])
            )


@pytest.mark.usefixtures("database")
async def test_parallel_links_cannot_make_a_cycle() -> None:
    engine = get_engine()
    async with AsyncSession(engine) as setup:
        theme = await make_theme(setup)
        first, second = [key(await make_concept(setup, theme)) for _ in range(2)]
        subject_id = theme.subject_id
        await setup.commit()
    try:
        async with AsyncSession(engine) as one, AsyncSession(engine) as two:
            await add_requirement(one, first, second)
            parallel = asyncio.create_task(add_requirement(two, second, first))
            await asyncio.sleep(0.2)
            assert not parallel.done()
            await one.commit()
            with pytest.raises(CycleError):
                await parallel
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.exec(delete(Subject).where(col(Subject.id) == subject_id))
            await cleanup.commit()
        await engine.dispose()


async def test_database_refuses_incorrect_links(session: AsyncSession) -> None:
    concept = await make_concept(session)
    same_theme = await make_concept(
        session, await session.get_one(Theme, concept.theme_id)
    )
    foreign = await make_concept(session)
    foreign_theme = await session.get_one(Theme, foreign.theme_id)
    subject_id = (await session.get_one(Theme, concept.theme_id)).subject_id

    await assert_refused(
        session,
        ConceptParent(
            concept_id=key(concept), parent_id=key(foreign), theme_id=concept.theme_id
        ),
        "fk_concept_parent_parent_id",
    )
    await assert_refused(
        session,
        ConceptPrerequisite(
            concept_id=key(concept),
            prerequisite_id=key(same_theme),
            theme_id=concept.theme_id,
            prerequisite_theme_id=concept.theme_id,
            subject_id=subject_id,
        ),
        "different_themes",
    )
    assert foreign_theme.subject_id != subject_id
    await assert_refused(
        session,
        ConceptPrerequisite(
            concept_id=key(concept),
            prerequisite_id=key(foreign),
            theme_id=concept.theme_id,
            prerequisite_theme_id=foreign.theme_id,
            subject_id=subject_id,
        ),
        "fk_concept_prerequisite_prerequisite_theme_id",
    )


async def test_json_content_and_generated_columns(session: AsyncSession) -> None:
    concept_id = key(await make_concept(session))
    contents = [
        (FixedExercise(question=CHOICE), "fixed", "multiple_choice"),
        (ScriptExercise(answer_type="open", script="..."), "script", "open"),
        (PromptExercise(prompt="Ask.", question=OPEN), "prompt", "open"),
    ]
    for content, origin, answer_type in contents:
        exercise = await save(
            session, Exercise(concept_id=concept_id, difficulty=5, content=content)
        )
        await session.refresh(exercise)
        assert exercise.content == content
        assert (exercise.origin, exercise.answer_type) == (origin, answer_type)
        exercise.content = FixedExercise(question=OPEN)
        await session.flush()
        assert (exercise.origin, exercise.answer_type) == ("fixed", "open")

    lesson = await save(session, Lesson(concept_id=concept_id))
    page = await save(
        session,
        LessonPage(
            lesson_id=key(lesson),
            position=1,
            text="See [sum](concept:1).",
            illustration=EquationIllustration(latex="1 + 1", alt="One plus one"),
        ),
    )
    assert page.illustration_type == "equation"
    page.illustration = ImageIllustration(
        source_id=1, source_image_id=1, alt="Two apples"
    )
    await session.flush()
    assert page.illustration_type == "image"


async def test_incorrect_json_content_is_refused(session: AsyncSession) -> None:
    concept_id = key(await make_concept(session))
    with pytest.raises(StatementError, match="question"):
        async with session.begin_nested():
            content: Any = {"origin": "prompt", "prompt": "Ask."}
            row = Exercise(concept_id=concept_id, difficulty=1, content=content)
            await save(session, row)
    with pytest.raises(ValidationError, match="must be correct"):
        MultipleChoiceQuestion(text="?", choices=(Choice(text="a", correct=False),) * 2)
    with pytest.raises(ValidationError, match="empty"):
        Box(left=0.5, top=0, right=0.5, bottom=1)


async def test_only_latest_attempt_keeps_answer(session: AsyncSession) -> None:
    exercise_id = key(await make_exercise(session))
    first = await record_attempt(
        session, exercise_id, score=0.5, confidence=0.8, answer=Answer(text="3")
    )
    latest = await record_attempt(
        session, exercise_id, score=1, answer=Answer(drawing_path="drawings/1.png")
    )
    for attempt in (first, latest):
        await session.refresh(attempt)
    assert (first.score, first.confidence, first.answer) == (0.5, 0.8, None)
    assert latest.confidence == 1
    assert latest.answer == Answer(drawing_path="drawings/1.png")
    await assert_refused(
        session,
        Completion(
            exercise_id=exercise_id, score=1, confidence=1, answer=Answer(text="2")
        ),
        "one_answer_per_exercise",
    )

    unknown = await record_dont_know(session, exercise_id)
    await session.refresh(latest)
    assert (unknown.score, unknown.confidence, latest.answer) == (0, None, None)
    assert await count(session, Completion) == 3


async def test_older_drawings_are_deleted(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    old, new = tmp_path / "old.png", tmp_path / "new.png"
    old.touch()
    new.touch()
    exercise_id = key(await make_exercise(session))

    await record_attempt(
        session, exercise_id, score=0, answer=Answer(drawing_path="old.png")
    )
    assert old.exists()
    for _ in range(2):
        await record_attempt(
            session, exercise_id, score=1, answer=Answer(drawing_path="new.png")
        )
        assert (old.exists(), new.exists()) == (False, True)
    await record_dont_know(session, exercise_id)
    assert not new.exists()


async def test_drawing_stays_if_attempt_fails(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    drawing = tmp_path / "old.png"
    drawing.touch()
    exercise_id = key(await make_exercise(session))
    await record_attempt(
        session, exercise_id, score=0, answer=Answer(drawing_path="old.png")
    )
    with pytest.raises(IntegrityError):
        await record_attempt(session, exercise_id, score=2)
    assert drawing.exists()


@pytest.mark.parametrize("path", ["/etc/passwd", "../.env", "a/../../b", ""])
def test_path_outside_storage_is_refused(path: str) -> None:
    with pytest.raises(ValidationError):
        Answer(drawing_path=path)


async def test_completion_rules(session: AsyncSession) -> None:
    exercise = await make_exercise(session)
    exercise_id, concept_id = key(exercise), exercise.concept_id
    completion = await save(session, Completion(concept_id=concept_id))
    assert completion.completed_at.tzinfo is not None

    refused: Iterable[tuple[Completion, str]] = [
        (Completion(), "one_item"),
        (
            Completion(
                concept_id=concept_id, exercise_id=exercise_id, score=1, confidence=1
            ),
            "one_item",
        ),
        (Completion(concept_id=concept_id, score=1), "result_only_for_exercise"),
        (Completion(exercise_id=exercise_id), "exercise_result"),
        (Completion(exercise_id=exercise_id, score=1), "exercise_result"),
        (
            Completion(exercise_id=exercise_id, score=1, dont_know=True),
            "exercise_result",
        ),
        (Completion(exercise_id=exercise_id, score=2, confidence=1), "_score"),
        (Completion(exercise_id=exercise_id, score=1, confidence=2), "_confidence"),
    ]
    for row, constraint in refused:
        await assert_refused(session, row, constraint)


async def test_references_and_deletion(session: AsyncSession) -> None:
    concept = await make_concept(session)
    theme = await session.get_one(Theme, concept.theme_id)
    part = await make_part(session)
    image = await save(
        session, SourceImage(source_part_id=key(part), image_path="1.png", box=BOX)
    )
    await save(
        session, SubjectSource(subject_id=theme.subject_id, source_id=part.source_id)
    )
    owner = {"concept_id": key(concept)}
    text_target = {"source_part_id": key(part), "start": 0, "length": 3}
    await save(session, SourceReference(**owner, **text_target))
    await save(session, SourceReference(**owner, source_image_id=key(image)))

    await assert_refused(session, SourceReference(**text_target), "one_owner")
    await assert_refused(session, SourceReference(**owner), "one_target")
    await assert_refused(
        session, SourceReference(**owner, source_part_id=key(part)), "text_range"
    )
    await assert_refused(
        session, SourceReference(**owner, **{**text_target, "length": 0}), "valid_range"
    )

    delete_source = delete(Source).where(col(Source.id) == part.source_id)
    with pytest.raises(IntegrityError, match="fk_source_reference"):
        async with session.begin_nested():
            await session.exec(delete_source)
    await session.exec(delete(Subject).where(col(Subject.id) == theme.subject_id))
    assert await count(session, Concept) == 0
    assert await count(session, SourceReference) == 0
    assert await count(session, SourcePart) == 1
    await session.exec(delete_source)
    assert await count(session, SourceImage) == 0
