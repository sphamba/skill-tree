"""Writes the lessons and exercises of concepts in the background.

The request is in the row of the concept, so that the work continues after a restart.
"""

import asyncio
import logging
from enum import StrEnum
from graphlib import TopologicalSorter

from openai import BadRequestError, OpenAIError, UnprocessableEntityError
from sqlalchemy import ColumnElement
from sqlmodel import col, func, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import ConfigurationError, get_settings
from api.db import get_engine, when_available
from api.models import Concept, Exercise, Ingestion, Lesson, Theme
from api.models.concept import ContentRequest
from api.models.ingestion import IngestionStep
from api.services.exercises import EXERCISES_PER_CONCEPT, add_exercises
from api.services.lessons import write_lesson
from api.services.llm import InvalidAnswerError
from api.services.writer import REQUIREMENTS

logger = logging.getLogger(__name__)

ANSWER_ERRORS = (InvalidAnswerError, BadRequestError, UnprocessableEntityError)
MAX_SERVICE_ERRORS = 5
"""After this number of concepts in sequence, the cause is the service."""

_tasks: dict[int, asyncio.Task[Exception | None]] = {}


class ContentStateError(ValueError):
    pass


class ContentState(StrEnum):
    NONE = "none"
    WRITING = "writing"
    READY = "ready"
    FAILED = "failed"


def content_state(concept: Concept, *, has_lesson: bool) -> ContentState:
    if concept.content_request:
        return ContentState.FAILED if concept.content_error else ContentState.WRITING
    return ContentState.READY if has_lesson else ContentState.NONE


def _in_subject(subject_id: int) -> ColumnElement[bool]:
    return col(Concept.theme_id).in_(
        select(Theme.id).where(Theme.subject_id == subject_id)
    )


async def request_lesson(
    session: AsyncSession, concept_id: int, instruction: str
) -> Concept:
    """Request a new lesson and the missing exercises, or continue a failed request."""
    concept = await session.get_one(Concept, concept_id, with_for_update=True)
    if concept.content_request and (not concept.content_error or concept_id in _tasks):
        raise ContentStateError("The lesson of this concept is being written.")
    if instruction or not concept.content_request:
        concept.content_request = ContentRequest(instruction=instruction)
    concept.content_error = None
    await session.commit()
    return concept


def start(concept_id: int) -> asyncio.Task[Exception | None]:
    """Do the request of the concept after its previous run."""
    previous = _tasks.get(concept_id)

    async def write_after_previous() -> Exception | None:
        if previous:
            await asyncio.wait([previous])
        return await when_available(lambda: _write(concept_id))

    def forget(task: asyncio.Task[Exception | None]) -> None:
        if _tasks.get(concept_id) is task:
            if previous and not previous.done():
                _tasks[concept_id] = previous
            else:
                del _tasks[concept_id]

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


async def stop() -> None:
    tasks = list(_tasks.values())
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def _write(concept_id: int) -> Exception | None:
    """Return the error if a part of the content is missing."""
    async with AsyncSession(get_engine()) as session:
        concept = await session.get_one(Concept, concept_id)
        request, title = concept.content_request, concept.title
    if request is None:
        return None
    failure: Exception | None = None
    messages = []
    # The lesson prepares the learner for the exercises, so it gets their questions.
    for name in ("Exercises", "Lesson") if request.lesson else ("Exercises",):
        try:
            if name == "Exercises":
                await add_exercises(concept_id)
            else:
                await write_lesson(concept_id, request.instruction)
        except (InvalidAnswerError, OpenAIError, ConfigurationError) as error:
            failure = error
            messages.append(f"{name}: {error}")
        except Exception as error:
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
    limit = asyncio.Semaphore(get_settings().ingestion_parallel_calls)

    async def write(concept_id: int, title: str) -> tuple[str, Exception | None]:
        async with limit:
            return title, await start(concept_id)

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
