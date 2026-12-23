import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable, Iterable
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError
from openai.types.chat import ChatCompletionMessageParam
from sqlmodel import col, delete, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.db import get_engine
from api.models import (
    Concept,
    ConceptParent,
    Exercise,
    Ingestion,
    IngestionPage,
    Source,
    SourcePart,
    SourceReference,
    Subject,
    SubjectSource,
    Theme,
)
from api.models.exercise import MultipleChoiceQuestion
from api.models.ingestion import IngestionStep, PageResult
from api.models.source import SourceKind, TextBox
from api.models.types import EMBEDDING_DIMENSIONS, Box
from api.services import (
    drawings,
    exercises,
    extraction,
    icons,
    ingestion,
    lessons,
    llm,
    sources,
    variants,
    writer,
)
from api.services.claude_code import UsageLimitError
from api.services.ingestion import IngestionStateError, new_session
from api.services.sources import SourceInUseError
from api.views.ingestions import read_progress, summaries

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("database")]

BOX = Box(left=0.1, top=0.1, right=0.9, bottom=0.2)
PAGES = ["## Sets\n\nA set is a group.", "", "A map needs sets.", "A map is a rule."]

ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">'
    '<circle cx="24" cy="24" r="18" stroke="line"/></svg>'
)

type Answer = Callable[[str, str], dict[str, Any]]


def page_concept(title: str, **values: Any) -> dict[str, Any]:
    return {
        "title": title,
        "description": f"About {title}.",
        "theme": "Basics",
        "explained": True,
        "requires": [],
        "blocks": [0],
        "images": [],
        **values,
    }


def new_concept(key: str, title: str, *requires: str) -> dict[str, Any]:
    return {
        "key": key,
        "title": title,
        "description": f"About {title}.",
        "theme": "Basics",
        "page_concepts": ["p1"],
        "requires": list(requires),
    }


def question(number: int) -> dict[str, Any]:
    choice = {"text": "Yes", "correct": True, "explanation": ""}
    choices = [choice, {**choice, "text": "No", "correct": False}]
    return {
        "question": f"Question {number}?",
        "choices": choices if number % 2 else [],
        "answer": "" if number % 2 else "Answer",
        "difficulty": number,
        "passages": [0],
    }


EMPTY_CHANGES: dict[str, Any] = {
    "new_concepts": [],
    "updates": [],
    "merges": [],
    "exercises": [],
    "ignored": [],
}
EMPTY_REVISION: dict[str, Any] = {
    "updates": [],
    "merges": [],
    "removed": [],
}


def answer(kind: str, prompt: str) -> dict[str, Any]:
    """A small model: page 1 has the concept Set, pages 3 and 4 have Map."""
    if kind == "PageAnswer":
        title = "Set" if "Page 1, text blocks:" in prompt else "Map"
        exercise = {**question(1), "concept": title, "blocks": [0], "images": []}
        del exercise["passages"]
        return {
            "concepts": [page_concept(title)],
            "exercises": [exercise] if title == "Set" else [],
        }
    if kind == "PageChanges":
        if "[p1] Set" in prompt:
            link = {"exercise": "e1", "concept": "x1"}
            changes = {"new_concepts": [new_concept("x1", "Set")], "exercises": [link]}
        elif "Map" not in prompt.partition("Similar")[0]:
            changes = {"new_concepts": [new_concept("x1", "Map", "nc1")]}
        else:
            update = {
                "key": "nc3",
                "page_concepts": ["p1"],
                "title": None,
                "description": None,
                "theme": None,
                "add_requires": [],
                "remove_requires": [],
            }
            changes = {"updates": [update]}
        return EMPTY_CHANGES | changes
    if kind == "Revision":
        if "maximum of 1" in prompt:
            return EMPTY_REVISION | {"merges": [{"into": "nc3", "merged": ["nc1"]}]}
        return EMPTY_REVISION
    if kind == "Themes":
        keys = re.findall(r"\[(nc\d+)\]", prompt)
        return {"themes": [{"title": "Basics", "concepts": keys}]}
    if kind == "ExerciseAnswer":
        count = int(prompt.partition("Number of exercises: ")[2][0])
        items = [question(number) for number in range(1, count + 1)]
        plan = {"calculated": False, "typed": False}
        return {"exercises": [item | plan for item in items]}
    if kind == "LessonAnswer":
        equation = {
            "kind": "equation",
            "picture": None,
            "equation": "1 + 1",
            "diagram": None,
            "alt": "One plus one",
        }
        page = {"heading": "Page", "text": "Text", "passages": [0]}
        return {"pages": [page | {"illustration": equation}]}
    if kind == "ConceptDescription":
        title = prompt.partition("Concept: ")[2].partition("\\n")[0]
        return {"description": f"Final {title}."}
    if kind == "DrawingAnswer":
        return {"problems": [], "svg": ICON}
    raise AssertionError(kind)


ROLES = {
    "PageAnswer": "reader",
    "PageChanges": "orchestrator",
    "Revision": "orchestrator",
    "Themes": "orchestrator",
    "ConceptDescription": "writer",
    "ExerciseAnswer": "writer",
    "LessonAnswer": "writer",
    "DrawingAnswer": "drawer",
}


class FakeModel:
    def __init__(self) -> None:
        self.answer: Answer = answer
        self.calls: list[str] = []
        self.active = self.most_active = 0

    async def complete(
        self,
        messages: Iterable[ChatCompletionMessageParam],
        *,
        response_format: Any,
        role: llm.Role,
    ) -> str:
        kind = response_format["json_schema"]["name"]
        assert role == ROLES[kind]
        self.calls.append(kind)
        self.active += 1
        self.most_active = max(self.active, self.most_active)
        await asyncio.sleep(0.01)
        self.active -= 1
        return json.dumps(self.answer(kind, str(list(messages)[1])))


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeModel:
    fake = FakeModel()

    async def embed(texts: list[str]) -> list[list[float]]:
        return [[float(len(text))] * EMBEDDING_DIMENSIONS for text in texts]

    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    (tmp_path / "page.png").write_bytes(b"image")
    monkeypatch.setattr(llm, "complete", fake.complete)
    monkeypatch.setattr(ingestion, "embed", embed)
    # One page in each call
    monkeypatch.setattr(extraction, "GROUP_CHARACTERS", 1)
    monkeypatch.setattr(ingestion, "BATCH_ITEMS", 1)
    return fake


@pytest.fixture
async def ids() -> AsyncIterator[tuple[int, int]]:
    """A subject and a converted source. The ingestion uses its own sessions."""
    async with new_session() as session:
        subject = Subject(title="Mathematics")
        source = Source(
            title="Book",
            kind=SourceKind.DOCUMENT,
            file_path="book.pdf",
            media_type="application/pdf",
            sha256="1" * 64,
        )
        session.add_all([subject, source])
        await session.flush()
        assert subject.id and source.id
        ids = subject.id, source.id
        for number, text in enumerate(PAGES, 1):
            boxes = [TextBox(start=0, end=len(text), box=BOX)] if text else []
            session.add(
                SourcePart(
                    source_id=source.id,
                    page_number=number,
                    text=text,
                    image_path="page.png",
                    text_boxes=boxes,
                )
            )
        await session.commit()
    yield ids
    async with new_session() as session:
        await session.exec(delete(Subject).where(col(Subject.id) == ids[0]))
        await session.exec(delete(Source).where(col(Source.id) == ids[1]))
        await session.commit()
    await get_engine().dispose()


async def ingest(ids: tuple[int, int]) -> int:
    async with new_session() as session:
        row = await ingestion.create_ingestion(session, *ids)
    assert row.id
    await ingestion.run(row.id)
    return row.id


async def load(ingestion_id: int) -> Ingestion:
    async with new_session() as session:
        return await session.get_one(Ingestion, ingestion_id)


async def count(session: AsyncSession, table: type) -> int:
    return (await session.exec(select(func.count()).select_from(table))).one()


async def test_ingestion_from_pages_to_exercises(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    ingestion_id = await ingest(ids)
    row = await load(ingestion_id)
    assert (row.step, row.error) == (IngestionStep.REVIEW, None)
    assert [item.title for item in row.draft.concepts.values()] == ["Set", "Map"]
    pages = [item.page_number for item in row.draft.concepts["nc3"].references]
    assert pages == [3, 4]
    # The empty page needs no call.
    assert model.calls.count("PageAnswer") == 3
    assert model.calls.count("Revision") == 1
    descriptions = [item.description for item in row.draft.concepts.values()]
    assert descriptions == ["Final Set.", "Final Map."]

    async with new_session() as session:
        assert await count(session, Concept) == 0
        await ingestion.approve(session, ingestion_id)
    await ingestion.run(ingestion_id)

    assert (await load(ingestion_id)).step == IngestionStep.DONE
    async with new_session() as session:
        concepts = (await session.exec(select(Concept).order_by(col(Concept.id)))).all()
        assert [item.title for item in concepts] == ["Set", "Map"]
        assert all(item.embedding is not None for item in concepts)
        link = (await session.exec(select(ConceptParent))).one()
        assert (link.concept_id, link.parent_id) == (concepts[1].id, concepts[0].id)
        assert await count(session, Exercise) == 10
        references = (await session.exec(select(SourceReference))).all()
        assert sum(item.exercise_id is not None for item in references) == 10


async def test_second_document_changes_approved_concepts(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    async with new_session() as session:
        theme = Theme(subject_id=ids[0], title="basics")
        session.add(theme)
        await session.flush()
        assert theme.id
        concept = Concept(
            theme_id=theme.id, title="Set", description="Old", from_sources=False
        )
        session.add(concept)
        await session.commit()

    def improve(kind: str, prompt: str) -> dict[str, Any]:
        if kind != "PageChanges":
            return answer(kind, prompt)
        if "[p1] Set" not in prompt:
            return EMPTY_CHANGES | {"ignored": ["p1"]}
        update = {
            "key": f"c{concept.id}",
            "page_concepts": ["p1"],
            "title": None,
            "description": "New",
            "theme": None,
            "add_requires": [],
            "remove_requires": [],
        }
        link = {"exercise": "e1", "concept": f"c{concept.id}"}
        return EMPTY_CHANGES | {"updates": [update], "exercises": [link]}

    prompts: list[str] = []

    def record(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "ConceptDescription":
            prompts.append(prompt)
        return improve(kind, prompt)

    model.answer = record
    ingestion_id = await ingest(ids)
    async with new_session() as session:
        unchanged = await session.get_one(Concept, concept.id)
        assert (unchanged.description, unchanged.from_sources) == ("Old", False)
    async with new_session() as session:
        await ingestion.approve(session, ingestion_id)
        changed = await session.get_one(Concept, concept.id)
        assert (changed.description, changed.from_sources) == ("Final Set.", True)
        assert len(prompts) == 1
        for text in ("description: New", "Approved description: Old", "A set is"):
            assert text in prompts[0]
        assert await count(session, Theme) == 1
        assert await count(session, SourceReference) == 2


async def test_condense_and_reject(model: FakeModel, ids: tuple[int, int]) -> None:
    ingestion_id = await ingest(ids)
    async with new_session() as session:
        with pytest.raises(IngestionStateError, match="already has this document"):
            await ingestion.create_ingestion(session, *ids)
        model.calls.clear()
        await ingestion.condense(session, ingestion_id, 1)
        with pytest.raises(IngestionStateError, match="condensing"):
            await ingestion.approve(session, ingestion_id)
    await ingestion.run(ingestion_id)
    row = await load(ingestion_id)
    assert row.step == IngestionStep.REVIEW
    assert model.calls == ["Revision", "Themes", "ConceptDescription"]
    assert list(row.draft.concepts) == ["nc3"]
    assert [item.concept for item in row.draft.exercises] == ["nc3"]

    async with new_session() as session:
        await ingestion.reject(session, ingestion_id)
        assert await count(session, Concept) == 0
        assert await count(session, SourcePart) == len(PAGES)
    assert await ingest(ids) != ingestion_id


async def test_only_a_rejected_document_can_be_read_again(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    ingestion_id = await ingest(ids)
    async with new_session() as session:
        assert await count(session, SubjectSource) == 1
        await ingestion.reject(session, ingestion_id)
        assert await count(session, SubjectSource) == 0
    ingestion_id = await ingest(ids)
    async with new_session() as session:
        await ingestion.approve(session, ingestion_id)
        with pytest.raises(IngestionStateError, match="already has this document"):
            await ingestion.create_ingestion(session, *ids)
        other = Subject(title="Physics")
        session.add(other)
        await session.flush()
        assert other.id
        row = await ingestion.create_ingestion(session, other.id, ids[1])
        assert row.id
        await session.delete(other)
        await session.commit()


async def test_progress_of_each_page(model: FakeModel, ids: tuple[int, int]) -> None:
    async with new_session() as session:
        row = await ingestion.create_ingestion(session, *ids)
        assert row.id
        progress = await read_progress(session, row.id)
        assert (progress.activity, progress.pages) == ("converting", "p" * len(PAGES))
        parts = await session.exec(
            select(SourcePart.id)
            .where(SourcePart.source_id == ids[1])
            .order_by(col(SourcePart.page_number))
        )
        rows = [
            IngestionPage(ingestion_id=row.id, source_part_id=part_id or 0)
            for part_id in parts
        ]
        rows[0].in_draft = True
        rows[1].result = PageResult()
        rows[2].error = "No answer"
        session.add_all(rows)
        await session.commit()
        progress = await read_progress(session, row.id)
    assert progress.activity == "reading"
    assert progress.pages == "drf".ljust(len(PAGES), "p")


def all_pages(kind: str, prompt: str) -> dict[str, Any]:
    """The answers for groups: each page with text explains the concept of its name."""
    names = {1: "Set", 3: "Map", 4: "Rule"}
    if kind == "PageAnswer":
        found = [name for page, name in names.items() if f"Page {page}, text" in prompt]
        concepts = [page_concept(name, blocks=[i]) for i, name in enumerate(found)]
        return {"concepts": concepts, "exercises": []}
    if kind == "PageChanges":
        found = [name for name in names.values() if f"] {name}: About" in prompt]
        found = [name for name in found if f"] {name}\\n" not in prompt]
        new = [
            {**new_concept(f"x{i}", name), "page_concepts": [f"p{i}"]}
            for i, name in enumerate(found, 1)
        ]
        return EMPTY_CHANGES | {"new_concepts": new}
    return answer(kind, prompt)


@pytest.fixture
def groups(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> FakeModel:
    """A model that reads all pages in one call."""
    monkeypatch.setattr(extraction, "GROUP_CHARACTERS", 100_000)
    monkeypatch.setattr(ingestion, "BATCH_ITEMS", 100)
    model.answer = all_pages
    return model


async def find_references(row: Ingestion) -> list[tuple[str, int, str]]:
    """Return the title, the page and the text of each reference."""
    async with new_session() as session:
        return [
            (
                concept.title,
                reference.page_number,
                (await session.get_one(SourcePart, reference.source_part_id)).text[
                    reference.start or 0 :
                ][: reference.length],
            )
            for concept in row.draft.concepts.values()
            for reference in concept.references
        ]


EXACT_REFERENCES = [("Set", 1, PAGES[0]), ("Map", 3, PAGES[2]), ("Rule", 4, PAGES[3])]


async def test_group_of_pages_keeps_exact_references(
    groups: FakeModel, ids: tuple[int, int]
) -> None:
    ingestion_id = await ingest(ids)
    row = await load(ingestion_id)
    assert row.step == IngestionStep.REVIEW
    assert groups.calls[:2] == ["PageAnswer", "PageChanges"]
    assert groups.calls.count("PageAnswer") == 1
    assert await find_references(row) == EXACT_REFERENCES
    async with new_session() as session:
        pages = await session.exec(
            select(IngestionPage).order_by(col(IngestionPage.source_part_id))
        )
        results = [page.result for page in pages]
    assert [len(result.concepts) for result in results if result] == [1, 0, 1, 1]


async def test_blocks_of_two_pages_make_two_references(
    groups: FakeModel, ids: tuple[int, int]
) -> None:
    def cite_all(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "PageAnswer":
            return {"concepts": [page_concept("Set", blocks=[0, 1])], "exercises": []}
        return all_pages(kind, prompt)

    groups.answer = cite_all
    row = await load(await ingest(ids))
    expected = [("Set", 1, PAGES[0]), ("Set", 3, PAGES[2])]
    assert await find_references(row) == expected


async def test_failed_group_is_split(groups: FakeModel, ids: tuple[int, int]) -> None:
    def cite_missing_block(kind: str, prompt: str) -> dict[str, Any]:
        result = all_pages(kind, prompt)
        if kind == "PageAnswer" and "Page 4, text blocks:" in prompt:
            result["concepts"][-1]["blocks"] = [9]
        return result

    groups.answer = cite_missing_block
    row = await load(await ingest(ids))
    assert row.step == IngestionStep.REVIEW
    assert await find_references(row) == EXACT_REFERENCES[:2]
    async with new_session() as session:
        failed = await session.exec(
            select(SourcePart.page_number)
            .join(IngestionPage)
            .where(col(IngestionPage.error).is_not(None))
        )
        assert failed.all() == [4]


async def test_failed_batch_of_results_is_split(
    groups: FakeModel, ids: tuple[int, int]
) -> None:
    def forget(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "PageChanges" and "[p2]" in prompt:
            return EMPTY_CHANGES
        return all_pages(kind, prompt)

    groups.answer = forget
    row = await load(await ingest(ids))
    assert (row.step, row.error) == (IngestionStep.REVIEW, None)
    assert await find_references(row) == EXACT_REFERENCES
    # Three results, then page 1, then pages 3 and 4, then each of them
    assert groups.calls.count("PageChanges") == 2 * llm.MAX_ATTEMPTS + 3


async def test_resume_uses_the_saved_results_of_a_group(
    groups: FakeModel, ids: tuple[int, int]
) -> None:
    def fail_to_add(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "PageChanges":
            raise APIConnectionError(request=httpx2.Request("POST", "http://llm.test"))
        return all_pages(kind, prompt)

    groups.answer = fail_to_add
    ingestion_id = await ingest(ids)
    row = await load(ingestion_id)
    assert (row.step, row.draft.concepts) == (IngestionStep.READING, {})

    groups.answer = all_pages
    groups.calls.clear()
    async with new_session() as session:
        await ingestion.resume(session, ingestion_id)
    await ingestion.run(ingestion_id)
    assert groups.calls == [
        "PageChanges",
        "Revision",
        "Themes",
        *["ConceptDescription"] * 3,
    ]
    assert await find_references(await load(ingestion_id)) == EXACT_REFERENCES


async def test_parallel_sections_make_one_concept_for_one_title(
    model: FakeModel, ids: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ingestion, "MIN_SECTION_GROUPS", 1)

    def same_title(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "PageAnswer":
            return {"concepts": [page_concept("Set")], "exercises": []}
        if kind == "PageChanges":
            return EMPTY_CHANGES | {"new_concepts": [new_concept("x1", "Set")]}
        return answer(kind, prompt)

    model.answer = same_title
    ingestion_id = await ingest(ids)
    row = await load(ingestion_id)
    assert (row.step, row.error) == (IngestionStep.REVIEW, None)
    references = await find_references(row)
    assert sorted(references) == [("Set", n, PAGES[n - 1]) for n in (1, 3, 4)]
    async with new_session() as session:
        assert all((await session.exec(select(IngestionPage.in_draft))).all())


async def test_many_failures_stop_the_reading(
    model: FakeModel, ids: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PARALLEL_CALLS", "1")
    get_settings.cache_clear()
    monkeypatch.setattr(ingestion, "MAX_FAILURES", 1)
    model.answer = lambda kind, prompt: {}
    row = await load(await ingest(ids))
    assert (row.step, bool(row.error)) == (IngestionStep.READING, True)
    assert model.calls.count("PageAnswer") < 3 * llm.MAX_ATTEMPTS


async def test_failed_page_can_be_read_again(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    def cite_missing_block(kind: str, prompt: str) -> dict[str, Any]:
        result = answer(kind, prompt)
        if kind == "PageAnswer" and "Page 4, text blocks:" in prompt:
            result["concepts"][0]["blocks"] = [9]
        return result

    model.answer = cite_missing_block
    ingestion_id = await ingest(ids)
    assert model.calls.count("PageAnswer") == 2 + llm.MAX_ATTEMPTS
    async with new_session() as session:
        failed = await session.exec(
            select(IngestionPage).where(col(IngestionPage.error).is_not(None))
        )
        assert "cites block 9" in (failed.one().error or "")
        row = await session.get_one(Ingestion, ingestion_id)
        [summary] = await summaries(session, [row])
        assert summary.pages_failed == 1
        assert summary.pages_done + summary.pages_failed == summary.pages

    model.answer = answer
    model.calls.clear()
    async with new_session() as session:
        await ingestion.resume(session, ingestion_id)
    await ingestion.run(ingestion_id)
    assert model.calls == [
        "PageAnswer",
        "PageChanges",
        "Revision",
        "Themes",
        "ConceptDescription",
    ]
    row = await load(ingestion_id)
    assert row.step == IngestionStep.REVIEW
    assert len(row.draft.concepts["nc3"].references) == 2


async def test_service_error_pauses_and_keeps_the_work(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    def fail_on_page_4(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "PageChanges" and "nc3" in prompt:
            raise APIConnectionError(request=httpx2.Request("POST", "http://llm.test"))
        return answer(kind, prompt)

    model.answer = fail_on_page_4
    ingestion_id = await ingest(ids)
    row = await load(ingestion_id)
    assert row.step == IngestionStep.READING
    assert row.error == "Connection error."
    assert len(row.draft.concepts) == 2

    model.answer = answer
    model.calls.clear()
    async with new_session() as session:
        await ingestion.resume(session, ingestion_id)
    await ingestion.run(ingestion_id)
    assert model.calls == [
        "PageChanges",
        "Revision",
        "Themes",
        *["ConceptDescription"] * 2,
    ]
    assert (await load(ingestion_id)).step == IngestionStep.REVIEW


async def test_usage_limit_stops_the_reading(
    model: FakeModel, ids: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PARALLEL_CALLS", "1")
    get_settings.cache_clear()

    def fail_after_page_2(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "PageAnswer" and model.calls.count(kind) > 2:
            raise UsageLimitError("It resets on Monday.")
        return answer(kind, prompt)

    model.answer = fail_after_page_2
    ingestion_id = await ingest(ids)
    row = await load(ingestion_id)
    assert (row.step, row.error) == (IngestionStep.READING, "It resets on Monday.")
    async with new_session() as session:
        pages = (await session.exec(select(IngestionPage))).all()
        assert sum(page.result is None for page in pages) == 1
        assert not any(page.error for page in pages)

        model.answer = answer
        model.calls.clear()
        await ingestion.resume(session, ingestion_id)
    await ingestion.run(ingestion_id)
    assert model.calls.count("PageAnswer") == 1
    assert (await load(ingestion_id)).step == IngestionStep.REVIEW


async def test_service_error_keeps_the_written_descriptions(
    model: FakeModel, ids: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PARALLEL_CALLS", "1")
    get_settings.cache_clear()

    def fail_on_map(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "ConceptDescription" and "Concept: Map" in prompt:
            raise APIConnectionError(request=httpx2.Request("POST", "http://llm.test"))
        return answer(kind, prompt)

    model.answer = fail_on_map
    ingestion_id = await ingest(ids)
    row = await load(ingestion_id)
    assert (row.step, row.error) == (IngestionStep.READING, "Connection error.")
    assert row.draft.written == ("nc1",)

    model.answer = answer
    model.calls.clear()
    async with new_session() as session:
        await ingestion.resume(session, ingestion_id)
    await ingestion.run(ingestion_id)
    assert model.calls == ["ConceptDescription"]
    row = await load(ingestion_id)
    assert row.step == IngestionStep.REVIEW
    descriptions = [item.description for item in row.draft.concepts.values()]
    assert descriptions == ["Final Set.", "Final Map."]


async def test_descriptions_get_one_glossary(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    async with new_session() as session:
        theme = Theme(subject_id=ids[0], title="Old")
        session.add(theme)
        await session.flush()
        old = Concept(theme_id=theme.id or 0, title="Group", description="A. B")
        session.add(old)
        await session.commit()
    prompts = []

    def keep(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "ConceptDescription":
            prompts.append(prompt)
        return answer(kind, prompt)

    model.answer = keep
    await ingest(ids)
    glossary = (
        rf"[c{old.id}] Group: A. B\n[nc1] Set: About Set.\n[nc3] Map: About Map.\n\n"
    )
    assert len(prompts) == 2
    assert all(glossary in prompt for prompt in prompts)


async def test_invalid_description_keeps_the_draft_text(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    def empty(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "ConceptDescription" and "Concept: Map" in prompt:
            return {"description": " "}
        return answer(kind, prompt)

    model.answer = empty
    row = await load(await ingest(ids))
    assert (row.step, row.error) == (IngestionStep.REVIEW, None)
    descriptions = [item.description for item in row.draft.concepts.values()]
    assert descriptions == ["Final Set.", "About Map."]


async def test_invalid_exercise_does_not_remove_the_others(
    model: FakeModel, ids: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(variants.random, "sample", lambda items, _: items[::-1])

    def one_without_answer(kind: str, prompt: str) -> dict[str, Any]:
        result = answer(kind, prompt)
        if kind == "ExerciseAnswer":
            result["exercises"][1]["answer"] = " "
        return result

    model.answer = one_without_answer
    ingestion_id = await ingest(ids)
    async with new_session() as session:
        await ingestion.approve(session, ingestion_id)
    await ingestion.run(ingestion_id)
    row = await load(ingestion_id)
    assert (row.step, row.error) == (
        IngestionStep.DONE,
        "Missing content for: Set, Map",
    )
    async with new_session() as session:
        rows = (await session.exec(select(Exercise).order_by(col(Exercise.id)))).all()
    assert len(rows) == 8
    first_correct = [
        item.question.choices[0].correct
        for item in rows
        if isinstance(item.question, MultipleChoiceQuestion)
    ]
    # The exercise of the document keeps its order. The others are mixed.
    assert first_correct == [True, *[False] * 5]


async def test_icons_are_added_only_where_they_are_missing(
    model: FakeModel, ids: tuple[int, int], tmp_path: Path
) -> None:
    drawn: list[str] = []

    def fail_on_map(kind: str, prompt: str) -> dict[str, Any]:
        if kind == "DrawingAnswer":
            if "Concept: Map" in prompt:
                raise APIConnectionError(
                    request=httpx2.Request("POST", "http://llm.test")
                )
            drawn.append(prompt)
        return answer(kind, prompt)

    model.answer = fail_on_map
    ingestion_id = await ingest(ids)
    async with new_session() as session:
        (await session.get_one(Subject, ids[0])).icon_path = "icons/mine.svg"
        await session.commit()
        await ingestion.approve(session, ingestion_id)
        session.add(
            Concept(
                theme_id=(await session.exec(select(Theme.id))).one() or 0,
                title="Outside",
                description="",
                from_sources=False,
            )
        )
        await session.commit()
    await ingestion.run(ingestion_id)
    row = await load(ingestion_id)
    assert (row.step, row.error) == (IngestionStep.DONE, None)
    async with new_session() as session:
        assert await count(session, Exercise) == 10
        assert (await session.get_one(Subject, ids[0])).icon_path == "icons/mine.svg"
        paths = dict(
            (await session.exec(select(Concept.title, Concept.icon_path))).all()
        )
    assert paths["Map"] is None
    assert paths["Set"] and paths["Outside"]
    svg = (tmp_path / paths["Set"]).read_text()
    icon, _ = drawings.place_labels("icon", drawings.sanitize("icon", ICON))
    assert svg == drawings.center("icon", icon)
    # Two calls for each of the theme, Set and Outside.
    assert len(drawn) == 6

    model.answer = answer
    model.calls.clear()
    await icons.add_missing_icons(ids[0])
    assert model.calls == ["DrawingAnswer"] * 2


def test_question_without_choices_and_answer() -> None:
    item = extraction.AnswerQuestion(
        question="Why?", choices=[], answer="", difficulty=1
    )
    with pytest.raises(ValueError, match='"Why\\?" has no choices and an empty'):
        item.convert()


async def test_ingestion_pauses_if_all_pages_fail(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    model.answer = lambda kind, prompt: {}
    row = await load(await ingest(ids))
    assert row.step == IngestionStep.READING
    assert row.error and "not valid" in row.error


async def test_only_one_run_and_limited_parallel_calls(
    model: FakeModel, ids: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PARALLEL_CALLS", "2")
    get_settings.cache_clear()
    async with new_session() as session:
        row = await ingestion.create_ingestion(session, *ids)
    assert row.id
    await asyncio.gather(ingestion.run(row.id), ingestion.run(row.id))
    assert model.calls.count("PageAnswer") == 3
    # The orchestrator can work at the same time as the page calls.
    assert model.most_active <= 3
    assert (await load(row.id)).step == IngestionStep.REVIEW


async def test_start_continues_interrupted_ingestion(
    model: FakeModel, ids: tuple[int, int]
) -> None:
    async with new_session() as session:
        row = await ingestion.create_ingestion(session, *ids)
    assert row.id
    await ingestion.start_interrupted()
    await asyncio.sleep(0.05)
    await ingestion.stop()
    interrupted = await load(row.id)
    assert (interrupted.step, interrupted.error) == (IngestionStep.READING, None)
    await ingestion.start_interrupted()
    await asyncio.wait(list(ingestion._tasks.values()))
    assert (await load(row.id)).step == IngestionStep.REVIEW


async def test_source_of_an_open_ingestion_stays(ids: tuple[int, int]) -> None:
    async def create() -> int:
        async with new_session() as session:
            return (await ingestion.create_ingestion(session, *ids)).id or 0

    async def delete() -> None:
        async with new_session() as session:
            await sources.delete_source(session, ids[1])

    ingestion_id = await create()
    with pytest.raises(SourceInUseError, match="open ingestion"):
        await delete()
    async with new_session() as session:
        await ingestion.reject(session, ingestion_id)

    # Only one of two parallel requests can succeed.
    results = await asyncio.gather(create(), delete(), return_exceptions=True)
    errors = [item for item in results if isinstance(item, Exception)]
    assert len(errors) == 1
    assert isinstance(errors[0], IngestionStateError | SourceInUseError)


async def test_creation_waits_for_the_deletion_of_the_source(
    ids: tuple[int, int],
) -> None:
    async with new_session() as deletion, new_session() as creation:
        await deletion.exec(delete(Source).where(col(Source.id) == ids[1]))
        task = asyncio.create_task(ingestion.create_ingestion(creation, *ids))
        await asyncio.sleep(0.1)
        await deletion.commit()
        with pytest.raises(IngestionStateError, match="was deleted"):
            await task


def test_prompts_have_no_unfilled_fields() -> None:
    for prompt in (
        extraction.PROMPT,
        exercises.PROMPT,
        exercises.CORRECTION_PROMPT,
        variants.VARIANT_PROMPT,
        lessons.PROMPT,
        lessons.CORRECTION_PROMPT,
        lessons.REPLACEMENT_PROMPT,
        writer.DESCRIPTION_PROMPT,
    ):
        assert "{" not in prompt


def test_routes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    started: list[int] = []
    monkeypatch.setattr(ingestion, "start", started.append)
    subject = client.post("/api/subjects", json={"title": "Routes"}).json()
    assert subject["language"] == "English"
    files = {"file": ("book.pdf", b"%PDF-1.7 routes", "application/pdf")}
    source = client.post("/api/sources", files=files).json()
    data = {"subject_id": subject["id"], "source_id": source["id"]}

    created = client.post("/api/ingestions", json=data)
    assert created.status_code == 201
    path = f"/api/ingestions/{created.json()['id']}"
    assert client.post("/api/ingestions", json=data).status_code == 409
    assert client.delete(f"/api/sources/{source['id']}").status_code == 409
    missing = client.post("/api/ingestions", json={**data, "source_id": 0})
    assert missing.status_code == 404
    details = client.get(path).json()
    assert (details["step"], details["pages"]) == ("reading", 0)
    assert details["draft"]["concepts"] == {}
    assert client.post(f"{path}/approve").status_code == 409
    wrong = client.post(f"{path}/condense", json={"max_concepts": 0})
    assert wrong.status_code == 422
    assert client.post(f"{path}/resume").json()["step"] == "reading"
    assert client.post(f"{path}/reject").json()["step"] == "rejected"
    assert client.post(f"{path}/reject").status_code == 409
    assert client.get("/api/ingestions/0").status_code == 404
    assert client.delete(f"/api/sources/{source['id']}").status_code == 204
    assert len(started) == 2
