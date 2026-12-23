"""Writes the lessons and exercises of concepts in the background.

The request is in the row of the concept or the exercise, so that the work continues
after a restart.
"""

import asyncio
import logging
from collections.abc import Iterable
from enum import StrEnum
from graphlib import TopologicalSorter

from openai import BadRequestError, OpenAIError, UnprocessableEntityError
from sqlalchemy import ColumnElement
from sqlmodel import col, func, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import ConfigurationError, get_settings
from api.db import exists, get_engine, when_available
from api.models import Concept, Exercise, Ingestion, Lesson, LessonPage, Theme
from api.models.concept import ContentRequest
from api.models.ingestion import IngestionStep
from api.services.calls import Priority, priority
from api.services.claude_code import UsageLimitError
from api.services.concepts import (
    ContentStateError,
    correct_concept,
    refuse_open_draft,
)
from api.services.exercises import (
    EXERCISES_PER_CONCEPT,
    add_exercises,
    correct_exercise,
    select_reported_variant,
)
from api.services.lessons import correct_lesson, write_lesson
from api.services.llm import InvalidAnswerError
from api.services.sandbox import ScriptError
from api.services.variants import make_variant
from api.services.writer import REQUIREMENTS, Work, WorkState

logger = logging.getLogger(__name__)

ANSWER_ERRORS = (InvalidAnswerError, BadRequestError, UnprocessableEntityError)
MAX_SERVICE_ERRORS = 5
"""After this number of concepts in sequence, the cause is the service."""

_tasks: dict[int, asyncio.Task[Exception | None]] = {}
_corrections: dict[int, asyncio.Task[None]] = {}
"""The tasks that correct an exercise, by its id."""
_concept_corrections: dict[int, asyncio.Task[None]] = {}
"""The tasks that correct a concept, by its id."""
_variants: dict[int, asyncio.Task[None]] = {}
"""The tasks that make the next variant of an exercise, by its id."""
_work: dict[int, Work] = {}
"""The present work of the tasks, by the id of the concept."""


class ContentState(StrEnum):
    NONE = "none"
    WRITING = "writing"
    READY = "ready"
    FAILED = "failed"


def content_state(concept: Concept, *, has_lesson: bool) -> ContentState:
    if concept.content_request:
        return ContentState.FAILED if concept.content_error else ContentState.WRITING
    return ContentState.READY if has_lesson else ContentState.NONE


def present_work(concept_id: int) -> Work:
    return _work.get(concept_id) or Work()


def _in_subject(subject_id: int) -> ColumnElement[bool]:
    return col(Concept.theme_id).in_(
        select(Theme.id).where(Theme.subject_id == subject_id)
    )


async def request_lesson(
    session: AsyncSession, concept_id: int, instruction: str
) -> Concept:
    """Request a new lesson and the missing exercises, or continue a failed request."""
    concept = await _lock_concept(session, concept_id)
    if instruction or not concept.content_request:
        concept.content_request = ContentRequest(instruction=instruction)
    concept.content_error = None
    await session.commit()
    return concept


async def report_lesson(
    session: AsyncSession, concept_id: int, page_id: int, report: str
) -> Concept:
    """Request the correction of an error in the present lesson."""
    concept = await _lock_concept(session, concept_id)
    page = select(LessonPage.id).join(Lesson)
    page = page.where(Lesson.concept_id == concept_id, LessonPage.id == page_id)
    if (await session.exec(page)).first() is None:
        raise ContentStateError(
            "The lesson changed after you opened this page. Read the new page first."
        )
    concept.content_request = ContentRequest(report=report, page_id=page_id)
    concept.content_error = None
    await session.commit()
    return concept


async def _lock_concept(session: AsyncSession, concept_id: int) -> Concept:
    # The session can contain the row from before the lock.
    concept = await session.get_one(
        Concept, concept_id, populate_existing=True, with_for_update=True
    )
    if concept.content_request and (not concept.content_error or concept_id in _tasks):
        raise ContentStateError("The lesson of this concept is being written.")
    return concept


async def report_exercise(
    session: AsyncSession, exercise_id: int, variant: int, report: str
) -> None:
    """Request the correction of an exercise, or continue a failed request."""
    # The session can contain the row from before the lock.
    exercise = await session.get_one(
        Exercise, exercise_id, populate_existing=True, with_for_update=True
    )
    if exercise.report is not None and (
        not exercise.report_error or exercise_id in _corrections
    ):
        raise ContentStateError("The model already corrects this exercise.")
    select_reported_variant(exercise, variant)
    exercise.report = report or exercise.report or ""
    exercise.report_error = None
    await session.commit()


async def report_concept(session: AsyncSession, concept_id: int, report: str) -> None:
    """Request the correction of a concept, or continue a failed request."""
    await refuse_open_draft(session, concept_id)
    concept = await _lock_concept(session, concept_id)
    if concept.report is not None and (
        not concept.report_error or concept_id in _concept_corrections
    ):
        raise ContentStateError("The model already examines a report of this concept.")
    corrected_exercise = select(Exercise.id).where(
        Exercise.concept_id == concept_id,
        col(Exercise.report).is_not(None),
        col(Exercise.report_error).is_(None),
    )
    if (await session.exec(corrected_exercise)).first() is not None:
        raise ContentStateError("The model corrects an exercise of this concept.")
    if not (report or concept.report):
        raise ContentStateError("There is no failed report to continue.")
    concept.report = report or concept.report
    concept.report_error = None
    await session.commit()


def start_concept_correction(concept_id: int) -> asyncio.Task[None]:
    task = asyncio.create_task(when_available(lambda: _correct(Concept, concept_id)))
    _concept_corrections[concept_id] = task
    task.add_done_callback(lambda _: _concept_corrections.pop(concept_id, None))
    return task


def start_correction(exercise_id: int) -> asyncio.Task[None]:
    if variant := _variants.get(exercise_id):
        variant.cancel()
    task = asyncio.create_task(when_available(lambda: _correct(Exercise, exercise_id)))
    _corrections[exercise_id] = task
    task.add_done_callback(lambda _: _corrections.pop(exercise_id, None))
    return task


def start_variant(exercise_id: int) -> None:
    """Make the next variant, if no task does it already."""
    if exercise_id in _variants:
        return
    with priority.set(Priority.REQUEST):
        task = asyncio.create_task(when_available(lambda: _make_variant(exercise_id)))
    _variants[exercise_id] = task
    task.add_done_callback(lambda _: _variants.pop(exercise_id, None))


def start(
    concept_id: int, order: Priority = Priority.REQUEST
) -> asyncio.Task[Exception | None]:
    """Do the request of the concept after its previous run."""
    previous = _tasks.get(concept_id)

    async def write_after_previous() -> Exception | None:
        if previous:
            await asyncio.wait([previous])
        try:
            return await when_available(lambda: _write(concept_id))
        finally:
            _work.pop(concept_id, None)

    def forget(task: asyncio.Task[Exception | None]) -> None:
        if _tasks.get(concept_id) is task:
            if previous and not previous.done():
                _tasks[concept_id] = previous
            else:
                del _tasks[concept_id]

    with priority.set(order):
        task = asyncio.create_task(write_after_previous())
    _tasks[concept_id] = task
    task.add_done_callback(forget)
    return task


async def start_interrupted() -> None:
    """Continue the requests that no running ingestion continues."""
    active = (
        select(Theme.id)
        .join(Ingestion, col(Ingestion.subject_id) == col(Theme.subject_id))
        .where(
            Ingestion.step == IngestionStep.EXERCISES, col(Ingestion.error).is_(None)
        )
    )
    async with AsyncSession(get_engine()) as session:
        ids = await session.exec(
            select(Concept.id).where(
                col(Concept.content_request).is_not(None),
                col(Concept.content_error).is_(None),
                col(Concept.theme_id).not_in(active),
            )
        )
        for concept_id in ids:
            if concept_id:
                start(concept_id)
        for table, start_task in (
            (Exercise, start_correction),
            (Concept, start_concept_correction),
        ):
            ids = await session.exec(
                select(table.id).where(
                    col(table.report).is_not(None), col(table.report_error).is_(None)
                )
            )
            for row_id in ids:
                if row_id:
                    start_task(row_id)


async def stop() -> None:
    await stop_work({**_tasks, **_concept_corrections}, {**_corrections, **_variants})


async def stop_work(concept_ids: Iterable[int], exercise_ids: Iterable[int]) -> None:
    """Stop the work on these concepts, on their content and on these exercises."""
    tasks = [
        tasks[key]
        for keys, groups in (
            (concept_ids, (_tasks, _concept_corrections)),
            (exercise_ids, (_corrections, _variants)),
        )
        for tasks in groups
        for key in keys
        if key in tasks
    ]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def _write(concept_id: int) -> Exception | None:
    """Return the error if a part of the content is missing."""
    async with AsyncSession(get_engine()) as session:
        concept = await session.get(Concept, concept_id)
        if concept is None or concept.content_request is None:
            return None
        request, title = concept.content_request, concept.title
    work = _work[concept_id] = Work()
    failure: Exception | None = None
    messages = []
    # The lesson prepares the learner for the exercises, so it gets their questions.
    for name in ("Exercises", "Lesson") if request.lesson else ("Exercises",):
        work.state = WorkState.EXERCISES if name == "Exercises" else WorkState.LESSON
        try:
            if name == "Exercises":
                await add_exercises(concept_id)
            elif request.report:
                with priority.set(Priority.LEARNER):
                    await correct_lesson(
                        concept_id, request.report, request.page_id, work
                    )
            else:
                await write_lesson(concept_id, request.instruction, work)
        except (InvalidAnswerError, OpenAIError, ConfigurationError) as error:
            failure = error
            messages.append(f"{name}: {error}")
            if isinstance(error, UsageLimitError):
                break
        except Exception as error:
            if not await exists(Concept, concept_id):
                logger.info("The concept was deleted during the work: %s", title)
                return None
            failure = error
            logger.exception("No content for %s", title)
            messages.append(f"{name}: Unexpected error. See the backend log.")
    async with AsyncSession(get_engine()) as session:
        await session.exec(
            update(Concept)
            .where(col(Concept.id) == concept_id)
            .values(
                {"content_error": "\n".join(messages)}
                if messages
                else {"content_error": None, "content_request": None}
            )
        )
        await session.commit()
    if messages:
        logger.warning("Missing content for %s: %s", title, messages)
    else:
        logger.info("Content written: %s", title)
    return failure


async def _correct(table: type[Concept | Exercise], row_id: int) -> None:
    name = f"{table.__name__} {row_id}"
    try:
        with priority.set(Priority.LEARNER):
            if table is Concept:
                await correct_concept(row_id)
                return
            is_changed = await correct_exercise(row_id)
        if is_changed:
            start_variant(row_id)
        return
    except (
        InvalidAnswerError,
        OpenAIError,
        ConfigurationError,
        ContentStateError,
    ) as error:
        message = str(error)
        logger.warning("%s is not corrected: %s", name, error)
    except Exception:
        if not await exists(table, row_id):
            logger.info("%s was deleted during the work", name)
            return
        message = "Unexpected error. See the backend log."
        logger.exception("%s is not corrected", name)
    async with AsyncSession(get_engine()) as session:
        await session.exec(
            update(table).where(col(table.id) == row_id).values(report_error=message)
        )
        await session.commit()


async def _make_variant(exercise_id: int) -> None:
    try:
        await make_variant(exercise_id)
    except (
        InvalidAnswerError,
        OpenAIError,
        ConfigurationError,
        ScriptError,
    ) as error:
        logger.warning("No new variant for exercise %d: %s", exercise_id, error)
    except Exception:
        if await exists(Exercise, exercise_id):
            logger.exception("No new variant for exercise %d", exercise_id)


async def write_missing(subject_id: int) -> list[str]:
    """Write the missing lessons and exercises of the concepts that the sources
    explain, and do the open requests. Return the titles of the failed concepts."""
    try:
        await _request_missing(subject_id)
        return await _write_requests(subject_id)
    except Exception as error:
        message = "Unexpected error. See the backend log."
        if isinstance(error, ConfigurationError | OpenAIError):
            message = str(error)
        await when_available(lambda: _fail_waiting(subject_id, message))
        raise


async def _write_requests(subject_id: int) -> list[str]:
    async with AsyncSession(get_engine()) as session:
        concepts = (
            await session.exec(
                select(Concept.id, Concept.title)
                .where(
                    _in_subject(subject_id), col(Concept.content_request).is_not(None)
                )
                .order_by(col(Concept.id))
            )
        ).all()
        titles = {concept_id: title for concept_id, title in concepts if concept_id}
        required: dict[int, list[int]] = {concept_id: [] for concept_id in titles}
        links = select(REQUIREMENTS.c.concept_id, REQUIREMENTS.c.required_id)
        for concept_id, required_id in await session.exec(links):
            if concept_id in titles and required_id in titles:
                required[concept_id].append(required_id)
    # Without this limit, all concepts wait for their diagrams, and none is ready early.
    limit = asyncio.Semaphore(get_settings().parallel_calls)

    async def write(concept_id: int, title: str) -> tuple[str, Exception | None]:
        async with limit:
            return title, await start(concept_id, Priority.BACKGROUND)

    tasks = [
        # The learner starts with the basic concepts.
        asyncio.create_task(write(concept_id, titles[concept_id]))
        for concept_id in TopologicalSorter(required).static_order()
    ]
    failed = set()
    service_errors = 0
    try:
        async for task in asyncio.as_completed(tasks):
            title, error = await task
            if error:
                failed.add(title)
            if isinstance(error, UsageLimitError):
                raise error
            if isinstance(error, ConfigurationError | OpenAIError) and not isinstance(
                error, ANSWER_ERRORS
            ):
                service_errors += 1
                if service_errors == min(MAX_SERVICE_ERRORS, len(tasks)):
                    raise error
            else:
                service_errors = 0
    finally:
        await _cancel(tasks)
    return [title for title in titles.values() if title in failed]


async def _fail_waiting(subject_id: int, error: str) -> None:
    """Save the error for the requests that no task does."""
    async with AsyncSession(get_engine()) as session:
        await session.exec(
            update(Concept)
            .where(
                _in_subject(subject_id),
                col(Concept.content_request).is_not(None),
                col(Concept.content_error).is_(None),
                col(Concept.id).not_in(_tasks),
            )
            .values(content_error=error)
        )
        await session.commit()


async def _cancel(tasks: list[asyncio.Task[tuple[str, Exception | None]]]) -> None:
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def _request_missing(subject_id: int) -> None:
    has_lesson = select(Lesson.id).where(Lesson.concept_id == Concept.id).exists()
    exercises = (
        select(func.count(col(Exercise.id)))
        .where(Exercise.concept_id == Concept.id)
        .scalar_subquery()
    )
    async with AsyncSession(get_engine()) as session:
        for lesson, missing in (
            (True, ~has_lesson),
            (False, exercises < EXERCISES_PER_CONCEPT),
        ):
            await session.exec(
                update(Concept)
                .where(
                    _in_subject(subject_id),
                    col(Concept.from_sources),
                    col(Concept.content_request).is_(None),
                    missing,
                )
                .values(content_request=ContentRequest(lesson=lesson))
            )
        await session.exec(
            update(Concept)
            .where(_in_subject(subject_id), col(Concept.content_request).is_not(None))
            .values(content_error=None)
        )
        await session.commit()
