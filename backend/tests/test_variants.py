import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlmodel import col, delete, func, select

from api.config import ConfigurationError, Settings
from api.db import get_engine
from api.main import app
from api.models import Completion, Concept, Exercise, Subject, Theme
from api.models.exercise import Choice, MultipleChoiceQuestion, OpenQuestion
from api.services import content, exercises, llm, variants
from api.services.ingestion import new_session
from api.services.sandbox import ScriptError
from api.services.scoring import AnswerScore

pytestmark = pytest.mark.usefixtures("database")

FIRST = MultipleChoiceQuestion(
    text="What is 1 + 1?",
    choices=(Choice(text="2", correct=True), Choice(text="3", correct=False)),
)
OPEN = OpenQuestion(text="Why?", reference_answer="Because.")


def output(number: int, **changes: Any) -> dict[str, Any]:
    choices = [
        {"text": f"${number + add}$", "correct": add == 1, "explanation": ""}
        for add in (1, 2)
    ]
    question = {"question": f"What is ${number} + 1$?", "choices": choices}
    return question | {"answer": ""} | changes


def answer(number: int) -> dict[str, Any]:
    return output(number) | {"solution": ""}


class Model:
    """Gives the answers, and keeps the prompts. An answer can be an error."""

    def __init__(self) -> None:
        self.answers: list[Any] = []
        self.prompts: list[str] = []
        self.gate = asyncio.Event()
        self.gate.set()

    async def complete(self, messages: Any, **_: Any) -> str:
        self.prompts.append(str(list(messages)[1:]))
        await self.gate.wait()
        result = self.answers.pop(0)
        if isinstance(result, Exception):
            raise result
        return json.dumps(result)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    fake = Model()
    monkeypatch.setattr(llm, "complete", fake.complete)
    return fake


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Replace the sandbox. A function gives the output for each seed."""

    def replace(output_of: Callable[[int], Any], *, works: bool = True) -> None:
        async def run_script(script: str, seed: int, seconds: int | None) -> str:
            result = output_of(seed)
            if isinstance(result, Exception):
                raise result
            return json.dumps(result)

        async def can_run_scripts() -> bool:
            return works

        monkeypatch.setattr(variants, "run_script", run_script)
        for module in (variants, exercises):
            monkeypatch.setattr(module, "can_run_scripts", can_run_scripts)

    return replace


type Add = Callable[..., Awaitable[int]]


@pytest.fixture
async def add() -> AsyncIterator[Add]:
    """Adds exercises to one concept. The services use their own sessions."""
    async with new_session() as session:
        subject = Subject(title="Numbers")
        session.add(subject)
        await session.flush()
        theme = Theme(subject_id=subject.id or 0, title="Theme")
        session.add(theme)
        await session.flush()
        concept = Concept(theme_id=theme.id or 0, title="Sum", description="A sum.")
        session.add(concept)
        await session.commit()
        subject_id, concept_id = subject.id, concept.id or 0

    async def add_exercise(**values: Any) -> int:
        values = {"question": FIRST, "difficulty": 1} | values
        row = Exercise(concept_id=concept_id, **values)
        async with new_session() as session:
            session.add(row)
            await session.commit()
            return row.id or 0

    yield add_exercise
    await content.stop()
    async with new_session() as session:
        await session.exec(delete(Subject).where(col(Subject.id) == subject_id))
        await session.commit()
    await get_engine().dispose()


@pytest.fixture
async def http() -> AsyncIterator[httpx2.AsyncClient]:
    transport = httpx2.ASGITransport(app)
    async with httpx2.AsyncClient(
        transport=transport, base_url="http://localhost/api"
    ) as client:
        yield client


async def load(exercise_id: int) -> Exercise:
    async with new_session() as session:
        return await session.get_one(Exercise, exercise_id)


async def load_all(concept_id: int) -> list[Exercise]:
    query = select(Exercise).where(Exercise.concept_id == concept_id)
    async with new_session() as session:
        return list(await session.exec(query.order_by(col(Exercise.id))))


async def count_attempts(exercise_id: int) -> int:
    count = select(func.count(col(Completion.id)))
    async with new_session() as session:
        rows = await session.exec(count.where(Completion.exercise_id == exercise_id))
        return rows.one()


async def wait_for_variant() -> None:
    await asyncio.gather(*content._variants.values())


def dont_know(variant: int, attempts: int) -> dict[str, Any]:
    return {"variant": variant, "attempts": attempts, "dont_know": True}


@pytest.mark.anyio
async def test_attempts_use_the_variant_that_the_learner_saw(
    model: Model, add: Add, http: httpx2.AsyncClient
) -> None:
    exercise_id = await add()
    path = f"/exercises/{exercise_id}/attempts"
    model.gate.clear()
    model.answers = [answer(5), answer(6), answer(7)]
    first = await http.post(path, json=dont_know(0, 0))
    assert first.json()["solution"]["text"] == FIRST.text

    # The new variant is not ready, so the learner has the same one again.
    assert (await http.post(path, json=dont_know(0, 1))).status_code == 201
    model.gate.set()
    await wait_for_variant()
    assert len(model.prompts) == 1
    row = await load(exercise_id)
    assert (row.variant_number, row.present_variant.text) == (1, "What is $5 + 1$?")
    assert row.question == FIRST

    # The variant became ready while the learner read the old one.
    late = await http.post(path, json=dont_know(0, 2))
    assert late.json()["solution"]["text"] == FIRST.text
    await wait_for_variant()
    assert "Present variant" in model.prompts[1]
    assert (await load(exercise_id)).variant_number == 2
    for variant in (0, 3, -1):
        response = await http.post(path, json=dont_know(variant, 3))
        assert response.status_code == 409
        assert "present question" in response.json()["detail"]
    report = {"variant": 0, "text": ""}
    response = await http.post(f"/exercises/{exercise_id}/report", json=report)
    assert response.status_code == 409
    assert await count_attempts(exercise_id) == 3

    choices = (await load(exercise_id)).present_variant.model_dump()["choices"]
    [correct] = [i for i, choice in enumerate(choices) if choice["correct"]]
    body = {"variant": 2, "attempts": 3, "selected_choices": [correct]}
    assert (await http.post(path, json=body)).json()["score"] == 1


@pytest.mark.anyio
@pytest.mark.parametrize("question", [FIRST, OPEN])
async def test_two_attempts_at_the_same_time_count_one_time(
    model: Model,
    add: Add,
    http: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    question: MultipleChoiceQuestion | OpenQuestion,
) -> None:
    both_are_in_work = asyncio.Barrier(2)

    async def score(*_: Any) -> AnswerScore:
        await both_are_in_work.wait()
        return AnswerScore(feedback="Good", score=1)

    monkeypatch.setattr("api.views.exercises.score_answer", score)
    model.answers = [ConfigurationError("No LLM")]
    exercise_id = await add(question=question)
    given = {"text": "Because"} if question is OPEN else {"selected_choices": [0]}
    path = f"/exercises/{exercise_id}/attempts"
    body = {"variant": 0, "attempts": 0} | given
    responses = await asyncio.gather(*(http.post(path, json=body) for _ in range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]
    assert await count_attempts(exercise_id) == 1
    await wait_for_variant()


@pytest.mark.anyio
async def test_failed_generation_keeps_the_present_variant(
    model: Model, add: Add, http: httpx2.AsyncClient
) -> None:
    exercise_id = await add()
    path = f"/exercises/{exercise_id}/attempts"
    same = answer(1) | {
        "question": FIRST.text,
        "choices": [
            {"text": item.text, "correct": item.correct, "explanation": ""}
            for item in FIRST.choices
        ],
    }
    three, equal = answer(1), answer(1)
    three["choices"] = [*three["choices"], {**three["choices"][1], "text": "9"}]
    equal["choices"] = [equal["choices"][0]] * 2
    model.answers = [same, three, equal, answer(4)]
    assert (await http.post(path, json=dont_know(0, 0))).status_code == 201
    await wait_for_variant()
    assert "The question is not new." in model.prompts[1]
    assert "must have 2 choices" in model.prompts[2]
    row = await load(exercise_id)
    assert (row.variant_number, row.variant) == (0, None)

    assert (await http.post(path, json=dont_know(0, 1))).status_code == 201
    await wait_for_variant()
    assert (await load(exercise_id)).variant_number == 1


@pytest.mark.anyio
async def test_script_variants_skip_bad_seeds(
    add: Add, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    exercise_id = await add(script="print()")
    no_correct = output(3)
    no_correct["choices"][0]["correct"] = False
    results = [
        ScriptError("Too slow"),
        no_correct,
        output(3, question="$\\frac{1$"),
        output(3, question="Null \0"),
        output(8),
    ]
    seeds = iter(range(100))
    monkeypatch.setattr(variants.random, "randrange", lambda _: next(seeds))
    run(lambda seed: results[seed])
    await variants.make_variant(exercise_id)
    row = await load(exercise_id)
    assert (row.variant_number, row.present_variant.text) == (1, "What is $8 + 1$?")

    run(lambda _: output(8))
    with pytest.raises(ScriptError, match="no new question"):
        await variants.make_variant(exercise_id)
    run(lambda _: output(9), works=False)
    await variants.make_variant(exercise_id)
    assert (await load(exercise_id)).model_dump() == row.model_dump()


def planned(
    number: int, *, calculated: bool = False, typed: bool = False
) -> dict[str, Any]:
    changes = {"choices": [], "answer": "Two"} if number > 2 else {}
    fields = {"difficulty": number, "passages": [], "calculated": calculated}
    fields["typed"] = typed
    return output(number, **changes) | fields


@pytest.mark.anyio
async def test_new_exercises_get_tested_scripts(
    model: Model, add: Add, run: Callable[..., None]
) -> None:
    concept_id = (await load(await add())).concept_id
    # The last test of the first script fails, so the model corrects it.
    outputs = iter([*(output(seed) for seed in range(9)), {}])
    run(lambda seed: next(outputs, output(seed + 20)))
    items = [planned(number, calculated=number == 1) for number in range(1, 5)]
    model.answers = [{"exercises": items}, {"script": "bad"}, {"script": "good"}]
    await exercises.add_exercises(concept_id)
    assert "Test 9 of the script failed" in model.prompts[2]
    rows = await load_all(concept_id)
    assert [row.script for row in rows] == [None, "good", None, None, None]
    assert rows[1].question.text == "What is $20 + 1$?"


@pytest.mark.anyio
@pytest.mark.parametrize("works", [True, False])
async def test_exercise_without_a_script(
    model: Model, add: Add, run: Callable[..., None], *, works: bool
) -> None:
    """The script always gives the same question, or the sandbox does not work."""
    concept_id = (await load(await add())).concept_id
    run(lambda _: output(1), works=works)
    items = [planned(number, calculated=number == 1) for number in range(1, 5)]
    model.answers = [{"exercises": items}, *[{"script": "same"}] * 3]
    await exercises.add_exercises(concept_id)
    assert len(model.answers) == (0 if works else 3)
    assert [row.script for row in await load_all(concept_id)] == [None] * 5


def calculation(number: int, **changes: Any) -> dict[str, Any]:
    solution = {"solution": f"{number + 1}", "tolerance": 0, "unit": "m"}
    rules = {"symbols": [], "form": "simplified", "explanation": "Add 1."}
    return {"question": f"What is ${number} + 1$?"} | solution | rules | changes


@pytest.mark.anyio
@pytest.mark.parametrize("works", [True, False])
async def test_calculation_needs_a_tested_script(
    model: Model,
    add: Add,
    http: httpx2.AsyncClient,
    run: Callable[..., None],
    *,
    works: bool,
) -> None:
    """Without a sandbox, the exercise is an open question."""
    concept_id = (await load(await add())).concept_id
    bad = iter(
        [
            calculation(1, solution="x"),
            *(calculation(number, tolerance=0.01) for number in range(10)),
        ]
    )
    run(lambda seed: next(bad, calculation(seed % 1000)), works=works)
    items = [planned(number) for number in range(1, 4)]
    items.append(planned(4, calculated=True, typed=True))
    only_typed = [item | {"typed": True} for item in items]
    model.answers = [
        {"exercises": only_typed},
        {"exercises": items},
        *[{"script": f"script {number}"} for number in range(3 if works else 0)],
    ]
    await exercises.add_exercises(concept_id)
    assert "must have `typed` false" in model.prompts[1]
    assert model.answers == []
    row = (await load_all(concept_id))[-1]
    if not works:
        assert (row.answer_type, row.script) == ("open", None)
        return
    for prompt, problem in zip(
        model.prompts[3:],
        ["does not know", "All solutions have few digits"],
        strict=False,
    ):
        assert problem in prompt
    assert (row.answer_type, row.script) == ("calculation", "script 2")

    # A correction keeps the type.
    correction = {
        "finding": "The unit is wrong.",
        "error": "original",
        "exercise": output(5, choices=[], answer="6 km")
        | {"difficulty": 4, "passages": []},
    }
    model.answers = []
    row = await correct(model, http, row.id or 0, correction, {"script": "new"})
    assert (row.answer_type, row.script, row.report) == ("calculation", "new", None)


@pytest.mark.anyio
async def test_new_exercises_have_both_types(model: Model, add: Add) -> None:
    concept_id = (await load(await add(question=OPEN))).concept_id
    items = [planned(number) for number in range(1, 5)]
    all_open = [item | {"choices": [], "answer": "Two"} for item in items]
    model.answers = [{"exercises": all_open}, {"exercises": items}]
    await exercises.add_exercises(concept_id)
    assert "Write 2 to 4 multiple-choice questions." in model.prompts[1]


async def correct(
    model: Model, http: httpx2.AsyncClient, exercise_id: int, *answers: Any
) -> Exercise:
    number = (await load(exercise_id)).variant_number
    model.answers = list(answers)
    model.prompts.clear()
    body = {"variant": number, "text": "Wrong"}
    response = await http.post(f"/exercises/{exercise_id}/report", json=body)
    assert response.status_code == 202
    await content._corrections[exercise_id]
    await wait_for_variant()
    return await load(exercise_id)


@pytest.mark.anyio
async def test_report_replaces_only_a_wrong_variant(
    model: Model, add: Add, http: httpx2.AsyncClient
) -> None:
    exercise_id = await add()
    model.answers = [answer(5)]
    await variants.make_variant(exercise_id)
    correction = {"finding": "", "error": "variant", "exercise": None}
    row = await correct(model, http, exercise_id, correction, answer(6))
    assert "$5 + 1$" in model.prompts[0] and "First variant" in model.prompts[0]
    assert (row.question, row.variant_number, row.report) == (FIRST, 3, None)
    assert row.present_variant.text == "What is $6 + 1$?"


@pytest.mark.anyio
@pytest.mark.parametrize("works", [True, False])
async def test_report_corrects_the_script(
    model: Model,
    add: Add,
    http: httpx2.AsyncClient,
    run: Callable[..., None],
    *,
    works: bool,
) -> None:
    """Without a sandbox, the corrected exercise has no script."""
    exercise_id = await add(script="old script")
    run(lambda seed: output(seed % 1000), works=works)
    correction = {
        "finding": "The sum is wrong.",
        "error": "original",
        "exercise": output(5) | {"difficulty": 1, "passages": []},
    }
    second = {"script": "new script"} if works else answer(6)
    row = await correct(model, http, exercise_id, correction, second)
    assert "old script" in model.prompts[0]
    assert row.variant_number == 2
    if works:
        assert "old script" in model.prompts[1] and "sum is wrong" in model.prompts[1]
        assert (row.script, row.question.text) == ("new script", "What is $0 + 1$?")
    else:
        assert (row.script, row.question.text) == (None, "What is $5 + 1$?")


def test_migration_keeps_the_exercises() -> None:
    engine = create_engine(Settings().database_url)
    config = Config("alembic.ini")
    question = FIRST.model_dump(mode="json")
    insert = """
        WITH s AS (
            INSERT INTO subject (title, description, language)
            VALUES ('S', '', 'English') RETURNING id
        ), t AS (
            INSERT INTO theme (subject_id, title, position)
            SELECT id, 'T', 0 FROM s RETURNING id
        ), c AS (
            INSERT INTO concept
                (theme_id, title, description, from_sources, new_information)
            SELECT id, 'C', '', false, false FROM t RETURNING id
        )
        INSERT INTO exercise (concept_id, difficulty, content)
        SELECT id, 1, CAST(:content AS jsonb) FROM c
    """
    old = {"origin": "fixed", "question": question}
    try:
        command.downgrade(config, "eb9c59d77b7f")
        with engine.begin() as connection:
            connection.execute(text(insert), {"content": json.dumps(old)})
        command.upgrade(config, "head")
        with engine.connect() as connection:
            [row] = connection.execute(
                text(
                    "SELECT question, variant, script, variant_number, answer_type "
                    "FROM exercise"
                )
            )
        assert tuple(row) == (question, None, None, 0, "multiple_choice")
        command.downgrade(config, "eb9c59d77b7f")
        with engine.connect() as connection:
            [content_row] = connection.execute(text("SELECT content FROM exercise"))
        assert content_row[0] == old
    finally:
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM subject WHERE title = 'S'"))
        engine.dispose()
