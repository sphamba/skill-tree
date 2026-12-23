import asyncio
import json
from collections.abc import AsyncIterator, Iterable
from pathlib import Path
from typing import Any

import httpx2
import pytest
from openai import APIConnectionError
from openai.types.chat import ChatCompletionMessageParam
from sqlalchemy.exc import OperationalError
from sqlmodel import col, delete, select

from api import db
from api.config import get_settings
from api.db import get_engine
from api.main import app
from api.models import (
    Concept,
    ConceptParent,
    Exercise,
    Ingestion,
    Lesson,
    Source,
    SourceImage,
    SourcePart,
    SourceReference,
    Subject,
    Theme,
)
from api.models.concept import ContentRequest
from api.models.exercise import OpenQuestion
from api.models.ingestion import ConceptEdit, Draft, DraftReference, IngestionStep
from api.models.source import SourceKind
from api.models.types import EMBEDDING_DIMENSIONS, Box
from api.services import content, ingestion, lessons, llm
from api.services.calls import Priority, priority
from api.services.claude_code import UsageLimitError
from api.services.completions import record_dont_know
from api.services.ingestion import new_session

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("database")]

TEXT = "A sum adds two numbers. The order is free."
DIAGRAM = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
    '<circle cx="200" cy="150" r="40" stroke="line"/></svg>'
)
ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">'
    '<circle cx="24" cy="24" r="9" stroke="line"/></svg>'
)
SEEN = {"variant": 0}
SERVICE_ERROR = APIConnectionError(request=httpx2.Request("POST", "http://llm.test"))


def illustration(kind: str, value: Any, alt: str = "Alt") -> dict[str, Any]:
    fields = {"picture": None, "equation": None, "diagram": None}
    return {"kind": kind, "alt": alt, **fields, kind: value}


def page(text: str, shown: dict[str, Any], *passages: int) -> dict[str, Any]:
    return {
        "heading": "Heading",
        "text": text,
        "passages": list(passages),
        "illustration": shown,
    }


def question(number: int, passages: list[int]) -> dict[str, Any]:
    choice = {"text": "Yes", "correct": True, "explanation": ""}
    return {
        "question": f"Question {number}?",
        "choices": [choice, choice | {"text": "No", "correct": False}]
        if number % 2
        else [],
        "answer": "" if number % 2 else "Answer",
        "difficulty": number,
        "passages": passages,
    }


def variant(number: int) -> dict[str, Any]:
    fields = question(number, [])
    del fields["difficulty"], fields["passages"]
    return fields | {"solution": "Steps"}


class FakeModel:
    """Each value of `answers` is an answer, an error, or a list for many calls."""

    def __init__(self) -> None:
        pages = [page("Text", illustration("equation", "1 + 1"), 0)]
        self.answers: dict[str, Any] = {
            "LessonAnswer": {"pages": pages},
            "DrawingAnswer": {"problems": [], "svg": DIAGRAM},
        }
        self.calls: list[str] = []
        self.prompts: list[str] = []
        self.active = 0
        self.priorities: dict[str, Priority] = {}
        self.gate = asyncio.Event()
        self.gate.set()

    async def wait_for_calls(self, count: int) -> None:
        async with asyncio.timeout(10):
            while self.active != count:  # noqa: ASYNC110
                await asyncio.sleep(0.01)

    async def complete(
        self,
        messages: Iterable[ChatCompletionMessageParam],
        *,
        response_format: Any,
        role: llm.Role,
    ) -> str:
        kind = response_format["json_schema"]["name"]
        roles = {"DrawingAnswer": "drawer", "VariantAnswer": "recipe"}
        assert role == roles.get(kind, "writer")
        prompt = str(list(messages)[1:])
        self.calls.append(kind)
        self.prompts.append(prompt)
        self.priorities[kind] = priority.get()
        self.active += 1
        try:
            await asyncio.sleep(0.01)
            await self.gate.wait()
        finally:
            self.active -= 1
        if kind == "ExerciseAnswer" and kind not in self.answers:
            count = int(prompt.partition("Number of exercises: ")[2][0])
            passages = [] if "Passages: (none)" in prompt else [0]
            items = [
                question(number, passages) | {"calculated": False, "typed": False}
                for number in range(1, count + 1)
            ]
            return json.dumps({"exercises": items})
        if kind == "VariantAnswer" and kind not in self.answers:
            return json.dumps(variant(6 if "Write an open question" in prompt else 7))
        answer = self.answers[kind]
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeModel:
    fake = FakeModel()
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    (tmp_path / "picture.png").write_bytes(b"image")
    monkeypatch.setattr(llm, "complete", fake.complete)
    return fake


class Data:
    subject: int
    source: int
    part: int
    image: int
    concept: int
    """The sources explain it. It requires `basic`."""
    basic: int
    outside: int


@pytest.fixture
async def data() -> AsyncIterator[Data]:
    """The service uses its own sessions, so the rows are really in the database."""
    data = Data()
    async with new_session() as session:

        async def save(row: Any) -> int:
            session.add(row)
            await session.flush()
            return row.id

        data.subject = await save(Subject(title="Numbers", language="French"))
        theme = await save(Theme(subject_id=data.subject, title="Theme"))
        data.source = await save(
            Source(
                title="Book",
                kind=SourceKind.DOCUMENT,
                file_path="book.pdf",
                media_type="application/pdf",
                sha256="2" * 64,
            )
        )
        data.part = await save(
            SourcePart(
                source_id=data.source,
                page_number=1,
                text=TEXT,
                image_path="page.png",
                text_boxes=[],
            )
        )
        data.image = await save(
            SourceImage(
                source_part_id=data.part,
                image_path="picture.png",
                box=Box(left=0, top=0, right=1, bottom=1),
                caption="Two apples",
            )
        )
        data.basic, data.concept, data.outside = [
            await save(
                Concept(
                    theme_id=theme,
                    title=title,
                    description=f"About {title}",
                    from_sources=title != "Outside",
                )
            )
            for title in ("Basic", "Sum", "Outside")
        ]
        for concept in (data.basic, data.concept, data.outside):
            await save(
                SourceReference(
                    concept_id=concept, source_part_id=data.part, start=0, length=23
                )
            )
        session.add(
            ConceptParent(concept_id=data.concept, parent_id=data.basic, theme_id=theme)
        )
        await session.commit()
    yield data
    await content.stop()
    async with new_session() as session:
        await session.exec(delete(Subject).where(col(Subject.id) == data.subject))
        await session.exec(delete(Source).where(col(Source.id) == data.source))
        await session.commit()
    await get_engine().dispose()


@pytest.fixture
async def http() -> AsyncIterator[httpx2.AsyncClient]:
    transport = httpx2.ASGITransport(app)
    async with httpx2.AsyncClient(
        transport=transport, base_url="http://localhost/api"
    ) as client:
        yield client


async def write(concept_id: int, instruction: str = "") -> Exception | None:
    async with new_session() as session:
        await content.request_lesson(session, concept_id, instruction)
    return await content.start(concept_id)


async def read(http: httpx2.AsyncClient, concept_id: int) -> dict[str, Any]:
    response = await http.get(f"/concepts/{concept_id}/lesson")
    assert response.status_code == 200
    return response.json()


async def load(concept_id: int) -> Concept:
    async with new_session() as session:
        return await session.get_one(Concept, concept_id)


async def exercises(concept_id: int) -> list[Exercise]:
    async with new_session() as session:
        rows = select(Exercise).where(Exercise.concept_id == concept_id)
        return list(await session.exec(rows.order_by(col(Exercise.id))))


async def test_lesson_with_each_illustration(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    text = (
        f"[Basic](concept:c{data.basic}), [again](concept:c{data.basic}), "
        f"[itself](concept:c{data.concept}), [unknown](concept:c0), [bad](concept:x)."
    )
    model.answers["LessonAnswer"] = {
        "pages": [
            page(text, illustration("picture", 0), 0),
            page("Two", illustration("equation", r"$\frac{1}{2}$")),
            page("Three", illustration("diagram", "A circle")),
        ]
    }
    assert (await read(http, data.concept))["state"] == "none"
    assert await write(data.concept) is None

    body = await read(http, data.concept)
    assert (body["state"], body["error"]) == ("ready", None)
    first, second, third = body["pages"]
    assert first["text"] == (
        f"## Heading\n\n[Basic](concept:{data.basic}), again, itself, unknown, bad."
    )
    assert first["illustration"] == {
        "type": "image",
        "alt": "Alt",
        "source_id": data.source,
        "source_image_id": data.image,
    }
    # The picture is also a reference.
    texts = [reference["text"] for reference in first["references"]]
    assert texts == [TEXT[:23], "Two apples"]
    assert second["illustration"]["latex"] == r"\frac{1}{2}"
    assert second["references"] == []
    assert third["illustration"]["source"].startswith("<svg")

    # The exercises come first, so that the lesson can prepare the learner for them.
    assert model.calls[:2] == ["ExerciseAnswer", "LessonAnswer"]
    assert "Question 5?" in model.prompts[1]
    assert "Basic: About Basic" in model.prompts[1]
    assert "French" in model.prompts[1]
    # The calls have the same start, and each concept of the subject is in it.
    glossary = (
        rf"no synonyms. The keys are not a part of the terms.\n[c{data.basic}] Basic: "
        rf"About Basic\n[c{data.concept}] Sum: About Sum\n[c{data.outside}] Outside: "
        r"About Outside\n\n"
    )
    starts = [prompt.partition("Theme: ")[0] for prompt in model.prompts[:2]]
    assert all(start.endswith(glossary) for start in starts)
    texts = [start.partition("Subject: ")[2] for start in starts]
    assert texts[0] == texts[1]
    assert len(await exercises(data.concept)) == 5


GOOD = illustration("equation", "1 + 1")
PICTURE = illustration("picture", 0)


@pytest.mark.parametrize(
    ("pages", "problem"),
    [
        ([], "1 to 12 pages"),
        ([page("a", illustration("equation", f"{i}")) for i in range(13)], "1 to 12"),
        ([page("word " * 151, GOOD)], "Page 1: The text has 151 words"),
        ([page(" ", GOOD)], "text is empty"),
        ([page("Text", GOOD, 1)], "number that does not exist"),
        ([page("Text", GOOD), page("Text", GOOD)], "Page 2: The illustration is"),
        ([page("Text", PICTURE), page("Text", {**PICTURE, "alt": "B"})], "Page 2: The"),
        ([page("![Picture](picture:0)", GOOD)], "only in `illustration`"),
        ([page("[a](https://a.test)", GOOD)], "Write links only"),
        ([page("[$x[0]$](concept:c1)", GOOD)], "Write links only"),
        ([page("Text", illustration("picture", 1))], "picture does not exist"),
        ([page("Text", illustration("equation", r"\frac{1"))], "one LaTeX equation"),
        ([page("Text", illustration("diagram", " "))], "`diagram` is empty"),
        ([page("Text", illustration("diagram", "A", ""))], "`alt` is empty"),
    ],
)
def test_invalid_lesson_is_refused(pages: list[dict[str, Any]], problem: str) -> None:
    image = SourceImage(
        id=1,
        source_part_id=1,
        image_path="a.png",
        box=Box(left=0, top=0, right=1, bottom=1),
    )
    answer = lessons.LessonAnswer.model_validate({"pages": pages})
    with pytest.raises(ValueError, match=problem):
        lessons.convert(answer, {1}, 1, [(image, 1)])


@pytest.mark.parametrize(
    ("replacement", "kind"),
    [
        (illustration("equation", "a + b"), "equation"),
        (illustration("picture", 0), "image"),
        (illustration("diagram", "A simple circle"), "diagram"),
        ({}, "equation"),
        (SERVICE_ERROR, "equation"),
    ],
)
async def test_failed_diagram_gets_a_replacement(
    model: FakeModel,
    data: Data,
    http: httpx2.AsyncClient,
    replacement: dict[str, Any] | Exception,
    kind: str,
) -> None:
    pages = [page("One", illustration("diagram", "A scene")), page("Two", GOOD)]
    model.answers["LessonAnswer"] = {"pages": pages}
    model.answers["DrawingAnswer"] = [
        SERVICE_ERROR,
        *[{"problems": [], "svg": DIAGRAM}] * 2,
    ]
    model.answers["NewIllustration"] = replacement
    assert await write(data.concept) is None
    [first, second] = (await read(http, data.concept))["pages"]
    assert first["illustration"]["type"] == kind
    assert second["illustration"]["latex"] == "1 + 1"
    if not replacement or replacement is SERVICE_ERROR:
        assert r"\text{Heading}" in first["illustration"]["latex"]


async def test_old_lesson_stays_until_the_new_one_is_ready(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    await write(data.concept)
    old = await read(http, data.concept)

    model.answers["LessonAnswer"] = {"pages": []}
    path = f"/concepts/{data.concept}/lesson"
    response = await http.post(path, json={"instruction": "x" * 501})
    assert response.status_code == 422
    model.gate.clear()
    model.calls.clear()
    model.prompts.clear()
    response = await http.post(path, json={"instruction": ' More "examples" '})
    assert response.status_code == 202
    assert response.json()["state"] == "writing"
    again = await http.post(path, json={})
    assert again.status_code == 409
    body = await read(http, data.concept)
    assert (body["state"], body["pages"]) == ("writing", old["pages"])

    model.gate.set()
    await content._tasks[data.concept]
    assert model.calls == ["LessonAnswer"] * llm.MAX_ATTEMPTS
    body = await read(http, data.concept)
    assert (body["state"], body["pages"]) == ("failed", old["pages"])
    assert "Lesson: " in body["error"]

    # The new try keeps the instruction.
    model.answers["LessonAnswer"] = {"pages": [page("New", GOOD)]}
    model.prompts.clear()
    assert (await http.post(path, json={})).status_code == 202
    await content._tasks[data.concept]
    assert 'learner: "More \\\\"examples\\\\""' in model.prompts[0]
    body = await read(http, data.concept)
    assert (body["state"], body["error"], body["id"]) == ("ready", None, old["id"])
    assert [item["text"] for item in body["pages"]] == ["## Heading\n\nNew"]
    async with new_session() as session:
        owners = await session.exec(
            select(SourceReference.lesson_page_id).where(
                col(SourceReference.lesson_page_id).is_not(None)
            )
        )
        assert owners.all() == []


async def test_failed_exercises_do_not_need_a_new_lesson(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    model.answers["ExerciseAnswer"] = {"exercises": []}
    assert await write(data.concept)
    body = await read(http, data.concept)
    assert (body["state"], len(body["pages"])) == ("failed", 1)
    assert body["error"].startswith("Exercises: ")

    del model.answers["ExerciseAnswer"]
    model.calls.clear()
    assert await write(data.concept) is None
    assert model.calls == ["ExerciseAnswer"]
    assert (await read(http, data.concept))["state"] == "ready"


async def test_content_of_an_outside_concept(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    async def theme() -> dict[str, Any]:
        subjects = (await http.get("/subjects")).json()
        [subject] = [item for item in subjects if item["id"] == data.subject]
        return subject["themes"][0]

    assert (await theme())["concepts"] == 2
    model.answers["LessonAnswer"] = {"pages": [page("Text", GOOD)]}
    assert await write(data.outside) is None
    assert not (await load(data.outside)).from_sources
    items = await exercises(data.outside)
    types = {item.answer_type for item in items}
    assert (len(items), types) == (5, {"multiple_choice", "open"})
    # The document only mentions the concept, so its passage is not a source.
    assert all("Passages: (none)" in prompt for prompt in model.prompts)
    async with new_session() as session:
        references = await session.exec(
            select(SourceReference).where(
                col(SourceReference.exercise_id).in_([item.id for item in items])
            )
        )
        assert references.all() == []
    assert (await theme())["concepts"] == 3


async def test_tree_shows_the_state(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    await write(data.concept)
    async with new_session() as session:
        for concept_id, error in ((data.basic, None), (data.outside, "Error")):
            row = await session.get_one(Concept, concept_id)
            row.content_request, row.content_error = ContentRequest(), error
        (await session.get_one(Concept, data.concept)).new_information = True
        await session.commit()
    nodes = (await http.get(f"/subjects/{data.subject}/tree")).json()["concepts"]
    fields = ("id", "content_state", "lesson_pages", "new_information")
    assert [tuple(node[field] for field in fields) for node in nodes] == [
        (data.basic, "writing", 0, False),
        (data.concept, "ready", 1, True),
        (data.outside, "failed", 0, False),
    ]


async def add_ingestion(data: Data, step: IngestionStep, draft: Draft) -> int:
    async with new_session() as session:
        row = Ingestion(
            subject_id=data.subject, source_id=data.source, step=step, draft=draft
        )
        session.add(row)
        await session.commit()
        assert row.id
        return row.id


async def test_new_document_marks_the_lesson(
    model: FakeModel,
    data: Data,
    http: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def embed(texts: list[str]) -> list[list[float]]:
        return [[1.0] * EMBEDDING_DIMENSIONS for _ in texts]

    monkeypatch.setattr(ingestion, "embed", embed)
    reference = DraftReference(
        page_number=1, source_part_id=data.part, start=24, length=18
    )
    edits = {
        f"c{data.concept}": ConceptEdit(references=(reference,)),
        f"c{data.basic}": ConceptEdit(title="Better title"),
        f"c{data.outside}": ConceptEdit(references=(reference,)),
    }

    async def approve() -> None:
        ingestion_id = await add_ingestion(
            data, IngestionStep.REVIEW, Draft(edits=edits)
        )
        async with new_session() as session:
            await ingestion.approve(session, ingestion_id)

    for concept_id in (data.concept, data.basic):
        await write(concept_id)
    model.answers["LessonAnswer"] = {"pages": [page("Text", GOOD)]}
    await write(data.outside)
    await approve()
    marks = {
        concept_id: (await read(http, concept_id))["new_information"]
        for concept_id in (data.concept, data.basic, data.outside)
    }
    assert marks == {data.concept: True, data.basic: False, data.outside: False}

    # The document explains the outside concept now.
    edits = {
        f"c{data.outside}": ConceptEdit(from_sources=True, references=(reference,))
    }
    await approve()
    assert (await read(http, data.outside))["new_information"]
    await write(data.outside)
    assert not (await read(http, data.outside))["new_information"]
    assert "The order is free." in model.prompts[-1]

    # A document that arrives while the writer works is also new information.
    model.gate.clear()
    async with new_session() as session:
        await content.request_lesson(session, data.outside, "")
    task = content.start(data.outside)
    await model.wait_for_calls(1)
    await approve()
    model.gate.set()
    assert await task is None
    assert (await read(http, data.outside))["new_information"]


async def test_restart_continues_the_work(model: FakeModel, data: Data) -> None:
    model.answers["LessonAnswer"] = [SERVICE_ERROR, {"pages": [page("Text", GOOD)]}]
    assert await write(data.concept)
    model.gate.clear()
    async with new_session() as session:
        await content.request_lesson(session, data.concept, "")
    content.start(data.concept)
    await model.wait_for_calls(1)
    await content.stop()
    row = await load(data.concept)
    assert row.content_request and row.content_error is None

    # The running ingestion of the subject does the open requests itself.
    ingestion_id = await add_ingestion(data, IngestionStep.EXERCISES, Draft())
    await content.start_interrupted()
    assert content._tasks == {}
    async with new_session() as session:
        (await session.get_one(Ingestion, ingestion_id)).error = "Paused"
        await session.commit()

    model.gate.set()
    model.calls.clear()
    await content.start_interrupted()
    await asyncio.gather(*content._tasks.values())
    assert model.calls == ["LessonAnswer"]
    assert (await load(data.concept)).content_request is None


async def test_second_run_adds_nothing(model: FakeModel, data: Data) -> None:
    async with new_session() as session:
        await content.request_lesson(session, data.concept, "")
    runs = [content._write(data.concept) for _ in range(2)]
    assert await asyncio.gather(*runs) == [None, None]
    assert len(await exercises(data.concept)) == 5
    async with new_session() as session:
        rows = select(Lesson).where(Lesson.concept_id == data.concept)
        assert len((await session.exec(rows)).all()) == 1


async def test_approved_ingestion_writes_missing_content(
    model: FakeModel,
    data: Data,
    http: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def add_missing_icons(subject_id: int) -> None:
        assert subject_id == data.subject

    monkeypatch.setattr(ingestion, "add_missing_icons", add_missing_icons)
    async with new_session() as session:
        why = OpenQuestion(text="Why?", reference_answer="Because.")
        session.add(Exercise(concept_id=data.basic, difficulty=1, question=why))
        await session.commit()
    ingestion_id = await add_ingestion(data, IngestionStep.EXERCISES, Draft())

    async def progress() -> tuple[int, int, int]:
        rows = (await http.get("/ingestions")).json()
        [row] = [row for row in rows if row["id"] == ingestion_id]
        return row["concepts"], row["concepts_ready"], row["concepts_failed"]

    assert await progress() == (2, 0, 0)
    diagrams = [
        page("a", illustration("diagram", name), 0) for name in ("One", "Two", "Three")
    ]
    model.answers["LessonAnswer"] = [
        {"pages": diagrams},
        *[{"pages": []}] * llm.MAX_ATTEMPTS,
    ]
    await ingestion.run(ingestion_id)
    assert await progress() == (2, 1, 1)
    row = (await http.get(f"/ingestions/{ingestion_id}")).json()
    assert row["step"] == "done"
    assert row["error"] in ("Missing content for: Basic", "Missing content for: Sum")
    assert len(await exercises(data.basic)) == 5
    assert (await read(http, data.outside))["state"] == "none"


async def test_progress_of_each_concept(
    model: FakeModel,
    data: Data,
    http: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ingestion_id = await add_ingestion(data, IngestionStep.EXERCISES, Draft())

    async def progress() -> dict[int, tuple[str, int, int]]:
        [theme] = (await http.get(f"/ingestions/{ingestion_id}/content")).json()
        assert theme["title"] == "Theme"
        states = {
            item["id"]: (item["state"], item["diagrams_done"], item["diagrams"])
            for item in theme["concepts"]
        }
        row = (await http.get(f"/ingestions/{ingestion_id}")).json()
        names = [state for state, *_ in states.values()]
        assert row["concepts"] == len(names)
        assert row["concepts_ready"] == names.count("ready")
        assert row["concepts_failed"] == names.count("failed")
        return states

    gates = {
        kind: asyncio.Event()
        for kind in ("ExerciseAnswer", "LessonAnswer", "First", "DrawingAnswer")
    }
    complete = model.complete

    async def complete_after_gate(
        messages: Iterable[ChatCompletionMessageParam], **options: Any
    ) -> str:
        messages = list(messages)
        kind = options["response_format"]["json_schema"]["name"]
        is_first = kind == "DrawingAnswer" and "First circle" in str(messages)
        await gates["First" if is_first else kind].wait()
        return await complete(messages, **options)

    monkeypatch.setattr(llm, "complete", complete_after_gate)
    model.answers["LessonAnswer"] = {
        "pages": [
            page("One", illustration("diagram", "First circle"), 0),
            page("Two", illustration("diagram", "Second circle")),
            page("Three", GOOD),
        ]
    }
    waiting = ("waiting", 0, 0)
    assert await progress() == {data.basic: waiting, data.concept: waiting}

    async with new_session() as session:
        await content.request_lesson(session, data.concept, "")
    task = content.start(data.concept)
    for gate, state in (
        (None, ("exercises", 0, 0)),
        ("ExerciseAnswer", ("lesson", 0, 0)),
        ("LessonAnswer", ("diagrams", 0, 2)),
        ("First", ("diagrams", 1, 2)),
    ):
        if gate:
            gates[gate].set()
        await asyncio.sleep(0.2)
        assert await progress() == {data.basic: waiting, data.concept: state}

    await content.stop()
    assert task.cancelled()
    assert await progress() == {data.basic: waiting, data.concept: waiting}

    gates["DrawingAnswer"].set()
    assert await content.start(data.concept) is None
    model.answers["LessonAnswer"] = {"pages": []}
    assert await write(data.basic)
    assert await progress() == {
        data.basic: ("failed", 0, 0),
        data.concept: ("ready", 0, 0),
    }
    assert not content._work.keys() & {data.basic, data.concept}


async def test_basic_concepts_come_first(
    model: FakeModel, data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with new_session() as session:
        concept = await session.get_one(Concept, data.concept)
        advanced = await session.get_one(Concept, data.basic)
        await session.exec(delete(ConceptParent))
        session.add(
            ConceptParent(
                concept_id=data.basic, parent_id=data.concept, theme_id=concept.theme_id
            )
        )
        advanced.title = "Advanced"
        await session.commit()
    monkeypatch.setenv("PARALLEL_CALLS", "1")
    get_settings.cache_clear()
    assert await content.write_missing(data.subject) == []
    lessons = [
        prompt
        for kind, prompt in zip(model.calls, model.prompts, strict=True)
        if kind == "LessonAnswer"
    ]
    assert ["Concept: Sum" in prompt for prompt in lessons] == [True, False]


async def test_service_error_pauses_the_ingestion(
    model: FakeModel,
    data: Data,
    http: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def add_missing_icons(subject_id: int) -> None:
        pass

    monkeypatch.setattr(ingestion, "add_missing_icons", add_missing_icons)
    model.answers["LessonAnswer"] = SERVICE_ERROR
    ingestion_id = await add_ingestion(data, IngestionStep.EXERCISES, Draft())
    await ingestion.run(ingestion_id)
    row = (await http.get(f"/ingestions/{ingestion_id}")).json()
    assert (row["step"], row["error"]) == ("exercises", "Connection error.")
    assert (await read(http, data.basic))["state"] == "failed"

    model.answers["LessonAnswer"] = {"pages": [page("Text", GOOD)]}
    model.calls.clear()
    async with new_session() as session:
        await ingestion.resume(session, ingestion_id)
    await ingestion.run(ingestion_id)
    assert model.calls == ["LessonAnswer"] * 2
    row = (await http.get(f"/ingestions/{ingestion_id}")).json()
    assert (row["step"], row["error"], row["concepts_ready"]) == ("done", None, 2)


@pytest.mark.parametrize("kind", ["LessonAnswer", "DrawingAnswer"])
async def test_usage_limit_after_the_approval(
    model: FakeModel,
    data: Data,
    http: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    monkeypatch.setenv("PARALLEL_CALLS", "1")
    get_settings.cache_clear()
    model.answers["LessonAnswer"] = {"pages": [page("Text", GOOD)]}
    model.answers["DrawingAnswer"] = {"problems": [], "svg": ICON}
    finished = model.answers[kind]
    model.answers[kind] = UsageLimitError("It resets on Monday.")
    ingestion_id = await add_ingestion(data, IngestionStep.EXERCISES, Draft())
    await ingestion.run(ingestion_id)
    row = (await http.get(f"/ingestions/{ingestion_id}")).json()
    assert (row["step"], row["error"]) == ("exercises", "It resets on Monday.")
    if kind == "LessonAnswer":
        assert model.calls.count(kind) == 1

    model.answers[kind] = finished
    model.calls.clear()
    async with new_session() as session:
        await ingestion.resume(session, ingestion_id)
    await ingestion.run(ingestion_id)
    row = (await http.get(f"/ingestions/{ingestion_id}")).json()
    assert (row["step"], row["error"], row["concepts_ready"]) == ("done", None, 2)
    assert ("LessonAnswer" in model.calls) == (kind == "LessonAnswer")


async def test_request_continues_after_a_database_error(
    model: FakeModel, data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_once = content._write
    runs = []

    async def fail_at_the_end(concept_id: int) -> Exception | None:
        runs.append(concept_id)
        if len(runs) == 1:
            raise OperationalError("UPDATE", {}, Exception("No connection"))
        return await write_once(concept_id)

    monkeypatch.setattr(content, "_write", fail_at_the_end)
    monkeypatch.setattr(db, "RETRY_SECONDS", 0)
    assert await write(data.concept) is None
    assert len(runs) == 2
    assert (await load(data.concept)).content_request is None


async def test_failed_ingestion_keeps_a_running_request(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    model.answers["LessonAnswer"] = {"pages": [page("Text", GOOD)]}
    model.gate.clear()
    path = f"/concepts/{data.outside}/lesson"
    assert (await http.post(path, json={"instruction": "First"})).status_code == 202
    running = content._tasks[data.outside]
    await model.wait_for_calls(1)

    async def fail(concept_id: int) -> Exception | None:
        return SERVICE_ERROR

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(content, "_write", fail)
        patch.setattr(content, "MAX_SERVICE_ERRORS", 2)
        with pytest.raises(APIConnectionError):
            await content.write_missing(data.subject)
    assert (await read(http, data.concept))["state"] == "failed"
    assert (await read(http, data.outside))["state"] == "writing"
    again = await http.post(path, json={"instruction": "Second"})
    assert again.status_code == 409

    model.gate.set()
    assert await running is None
    assert (await read(http, data.outside))["state"] == "ready"
    assert (await http.post(path, json={"instruction": "Second"})).status_code == 202
    await content._tasks[data.outside]
    assert "Second" in model.prompts[-1]


async def test_missing_concept(http: httpx2.AsyncClient) -> None:
    assert (await http.get("/concepts/0/lesson")).status_code == 404
    assert (await http.post("/concepts/0/lesson", json={})).status_code == 404


def corrected(number: int, text: str, shown: Any = None) -> dict[str, Any]:
    return {"number": number, **page(text, shown, 0)}


async def test_report_changes_only_the_pages_with_the_error(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    first = page("A [base](concept:c0) sum is 1.", GOOD)
    first["text"] = first["text"].replace("c0", f"c{data.basic}")
    second = page("A sum is 2.", illustration("diagram", "Two circles"))
    model.answers["LessonAnswer"] = {"pages": [first, second]}
    await write(data.concept)
    old = await read(http, data.concept)
    async with new_session() as session:
        (await session.get_one(Concept, data.concept)).new_information = True
        await session.commit()

    path = f"/concepts/{data.concept}/lesson/report"
    report = {"page_id": old["pages"][1]["id"], "text": ' The "sum" is 3 '}
    for wrong in ({"text": " "}, {"text": "x" * 501}):
        assert (await http.post(path, json=report | wrong)).status_code == 422
    assert (await http.post(path, json=report | {"page_id": 0})).status_code == 409

    model.calls.clear()
    model.prompts.clear()
    model.answers["LessonCorrection"] = [
        {"finding": "", "pages": [corrected(3, "New")]},
        SERVICE_ERROR,
        {"finding": "", "pages": [corrected(2, "A sum is 3.")]},
    ]
    responses = await asyncio.gather(*(http.post(path, json=report) for _ in range(2)))
    assert sorted(response.status_code for response in responses) == [202, 409]
    await content._tasks[data.concept]
    body = await read(http, data.concept)
    assert (body["state"], body["correcting"]) == ("failed", True)
    assert body["pages"] == old["pages"]
    assert "This page does not exist." in model.prompts[1]

    # The new try keeps the report.
    assert await write(data.concept) is None
    prompt = model.prompts[-1]
    assert f"[base](concept:c{data.basic})" in prompt
    assert "[Page 2]" in prompt and "<circle" in prompt
    assert 'was on page 2. Report of the learner: "The \\\\"sum\\\\" is 3"' in prompt
    assert set(model.calls) == {"LessonCorrection"}
    assert model.priorities["LessonCorrection"] == Priority.LEARNER
    body = await read(http, data.concept)
    assert (body["state"], body["correcting"]) == ("ready", False)
    assert body["new_information"]
    assert body["pages"][0] == old["pages"][0]
    changed, before = body["pages"][1], old["pages"][1]
    assert changed["text"] == "## Heading\n\nA sum is 3."
    assert changed["illustration"] == before["illustration"]
    assert len(changed["references"]) == 1

    report["page_id"] = changed["id"]
    model.answers["LessonCorrection"] = {"finding": "It is correct.", "pages": []}
    assert (await http.post(path, json=report)).status_code == 202
    await content._tasks[data.concept]
    assert await read(http, data.concept) == body


async def add_attempts(concept_id: int) -> list[Exercise]:
    rows = await exercises(concept_id)
    async with new_session() as session:
        for row in rows:
            await record_dont_know(session, row.id or 0)
    return rows


async def list_exercises(
    http: httpx2.AsyncClient, concept_id: int
) -> dict[int, dict[str, Any]]:
    response = await http.get(f"/concepts/{concept_id}/exercises")
    return {item["id"]: item for item in response.json()}


async def test_report_corrects_the_first_variant(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    await write(data.concept)
    old, *_ = await add_attempts(data.concept)
    before = await list_exercises(http, data.concept)
    path = f"/exercises/{old.id}/report"
    assert (await http.post(path, json=SEEN | {"text": "x" * 501})).status_code == 422
    assert (await http.post("/exercises/0/report", json=SEEN)).status_code == 404

    model.gate.clear()
    model.prompts.clear()
    model.answers["ExerciseCorrection"] = [
        {"finding": "", "error": "original", "exercise": question(2, [0])},
        SERVICE_ERROR,
    ]
    body = SEEN | {"text": ' "No" is correct '}
    responses = await asyncio.gather(*(http.post(path, json=body) for _ in range(2)))
    assert sorted(response.status_code for response in responses) == [202, 409]
    assert (await list_exercises(http, data.concept))[old.id or 0]["correcting"]
    model.gate.set()
    await content._corrections[old.id or 0]
    assert "Keep the answer type" in model.prompts[1]
    failed = await list_exercises(http, data.concept)
    assert failed.pop(old.id or 0).pop("correction_error")
    assert failed.items() <= before.items()

    # The new try keeps the report, and it continues after a restart.
    model.gate.clear()
    assert (await http.post(path, json=SEEN)).status_code == 202
    await model.wait_for_calls(1)
    await content.stop()
    model.gate.set()
    model.answers["ExerciseCorrection"] = {
        "finding": "",
        "error": "original",
        "exercise": question(5, [0]) | {"question": "Correct?"},
    }
    await content.start_interrupted()
    await asyncio.gather(*content._corrections.values())
    model_prompts = [item for item in model.prompts if "Report of the learner" in item]
    await asyncio.gather(*content._variants.values())
    prompt = model_prompts[-1]
    assert 'Report of the learner: "\\\\"No\\\\" is correct"' in prompt
    assert "Question 1?" in prompt and '"correct":true' in prompt
    after = await list_exercises(http, data.concept)
    new, shown_before = after.pop(old.id or 0), before.pop(old.id or 0)
    assert after == before
    assert (new["text"], new["variant"]) == ("Question 7?", 2)
    same = ("difficulty", "passed", "attempts", "correcting")
    assert [new[name] for name in same] == [shown_before[name] for name in same]
    [row, *_] = await exercises(data.concept)
    assert (row.id, row.question.text) == (old.id, "Correct?")


async def test_report_without_an_error_keeps_the_exercise(
    model: FakeModel, data: Data, http: httpx2.AsyncClient
) -> None:
    await write(data.concept)
    old, *_ = await add_attempts(data.concept)
    before = await list_exercises(http, data.concept)
    model.answers["ExerciseCorrection"] = {
        "finding": "Correct.",
        "error": "none",
        "exercise": None,
    }
    path = f"/exercises/{old.id}/report"
    assert (await http.post(path, json=SEEN)).status_code == 202
    await content._corrections[old.id or 0]
    assert await list_exercises(http, data.concept) == before
    assert model.priorities["ExerciseCorrection"] == Priority.LEARNER


async def test_deletion_of_a_subject_stops_its_work(
    model: FakeModel,
    data: Data,
    http: httpx2.AsyncClient,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await write(data.concept)
    [exercise, *_] = await exercises(data.concept)
    (tmp_path / "icons").mkdir()
    for name in ("own", "shared"):
        (tmp_path / f"icons/{name}.svg").write_text("<svg/>")
    async with new_session() as session:
        other = Subject(title="Other", icon_path="icons/shared.svg")
        session.add(other)
        subject = await session.get_one(Subject, data.subject)
        subject.icon_path = "icons/shared.svg"
        (await session.get_one(Concept, data.basic)).icon_path = "icons/own.svg"
        await session.commit()

    model.gate.clear()
    ingestion.start(await add_ingestion(data, IngestionStep.EXERCISES, Draft()))
    path = f"/concepts/{data.outside}/lesson"
    assert (await http.post(path, json={})).status_code == 202
    path = f"/exercises/{exercise.id}/report"
    assert (await http.post(path, json=SEEN)).status_code == 202
    await model.wait_for_calls(3)

    try:
        path = f"/subjects/{data.subject}"
        assert (await http.delete(path)).status_code == 204
        assert model.active == 0
        assert (ingestion._tasks, content._tasks, content._corrections) == ({}, {}, {})
        assert not content._work.keys() & {data.basic, data.concept, data.outside}
        assert (await http.delete(path)).status_code == 404
        assert (await http.get(f"{path}/tree")).status_code == 404
        files = [file.name for file in (tmp_path / "icons").iterdir()]
        assert files == ["shared.svg"]
        async with new_session() as session:
            assert await session.get(Source, data.source)
            assert await session.get(Concept, data.concept) is None
    finally:
        async with new_session() as session:
            await session.delete(other)
            await session.commit()
    assert [item for item in caplog.records if item.levelname == "ERROR"] == []


async def test_work_of_a_different_process_ends_after_the_deletion(
    model: FakeModel, data: Data, caplog: pytest.LogCaptureFixture
) -> None:
    await write(data.concept)
    [exercise, *_] = await exercises(data.concept)
    model.answers["ExerciseCorrection"] = {
        "finding": "",
        "error": "original",
        "exercise": question(1, [0]),
    }
    async with new_session() as session:
        await content.request_lesson(session, data.concept, "")
        await content.report_exercise(session, exercise.id or 0, 0, "")
    model.gate.clear()
    ingestion_id = await add_ingestion(data, IngestionStep.EXERCISES, Draft())
    tasks = [
        asyncio.create_task(ingestion.run(ingestion_id)),
        content.start_correction(exercise.id or 0),
    ]
    await model.wait_for_calls(3)
    async with new_session() as session:
        await session.exec(delete(Subject).where(col(Subject.id) == data.subject))
        await session.commit()
    model.gate.set()
    await asyncio.gather(*tasks)
    assert [item for item in caplog.records if item.levelname == "ERROR"] == []
