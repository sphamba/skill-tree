import asyncio
import logging
from collections.abc import Iterable, Sequence
from itertools import batched, groupby
from math import ceil, sqrt, sumprod

from openai import BadRequestError, OpenAIError, UnprocessableEntityError
from psycopg.errors import ForeignKeyViolation
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import defer
from sqlmodel import col, delete, func, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import ConfigurationError
from api.db import exists, get_engine, when_available
from api.models import (
    Concept,
    ConceptParent,
    ConceptPrerequisite,
    Exercise,
    Ingestion,
    IngestionPage,
    Source,
    SourceImage,
    SourcePart,
    SourceReference,
    Subject,
    SubjectSource,
    Theme,
)
from api.models.ingestion import (
    OPEN_STEPS,
    Draft,
    DraftConcept,
    DraftReference,
    IngestionStep,
    PageResult,
)
from api.services.calls import Priority, for_each, priority
from api.services.concepts import add_requirement
from api.services.content import write_missing
from api.services.conversion import ConversionError
from api.services.embeddings import embed
from api.services.extraction import (
    Page,
    extract,
    make_group,
    make_pages,
    split_pages,
)
from api.services.icons import add_missing_icons
from api.services.llm import InvalidAnswerError
from api.services.orchestrator import (
    Tree,
    add_pages,
    arrange_themes,
    best_tree_size,
    describe_headings,
    revise,
)
from api.services.sources import ensure_parts
from api.services.writer import make_glossary, write_description

logger = logging.getLogger(__name__)

SIMILAR_PER_CONCEPT = 3
MAX_SIMILAR = 30
# The number of page concepts and exercises in one call of the orchestrator.
BATCH_ITEMS = 24
# The sections of a long document go into the draft at the same time. Adjacent pages
# have related concepts, so the calls of one section run one after the other.
MAX_SECTIONS = 4
MIN_SECTION_GROUPS = 10
# After this number of failures without a result, the cause is not the pages.
MAX_FAILURES = 10
LOCK_CLASS = 1
WORK_STEPS = (IngestionStep.READING, IngestionStep.CONDENSING, IngestionStep.EXERCISES)
PAGE_ERRORS = (InvalidAnswerError, BadRequestError, UnprocessableEntityError)
PAUSE_ERRORS = (
    ConfigurationError,
    ConversionError,
    InvalidAnswerError,
    OpenAIError,
)

_tasks: dict[int, asyncio.Task[None]] = {}


class IngestionStateError(ValueError):
    """The ingestion or the subject is not in the correct step for the request."""


def new_session() -> AsyncSession:
    return AsyncSession(get_engine(), expire_on_commit=False)


async def load_tree(session: AsyncSession, subject_id: int, draft: Draft) -> Tree:
    themes = await session.exec(
        select(Theme)
        .where(Theme.subject_id == subject_id)
        .order_by(col(Theme.position), col(Theme.id))
    )
    approved_themes = {f"t{theme.id}": theme.title for theme in themes}
    in_subject = (
        select(Concept.id).join(Theme).where(Theme.subject_id == subject_id).subquery()
    )
    requires: dict[int, list[str]] = {}
    for query in (
        select(ConceptParent.concept_id, ConceptParent.parent_id).join(
            in_subject, col(ConceptParent.concept_id) == in_subject.c.id
        ),
        select(
            ConceptPrerequisite.concept_id, ConceptPrerequisite.prerequisite_id
        ).where(ConceptPrerequisite.subject_id == subject_id),
    ):
        for concept_id, required_id in await session.exec(query):
            requires.setdefault(concept_id, []).append(f"c{required_id}")
    concepts = await session.exec(
        select(Concept)
        .join(in_subject, col(Concept.id) == in_subject.c.id)
        .options(defer(Concept.embedding))  # ty: ignore[invalid-argument-type]
        .order_by(col(Concept.id))
    )
    approved = {
        f"c{concept.id}": DraftConcept(
            title=concept.title,
            description=concept.description,
            theme=f"t{concept.theme_id}",
            from_sources=concept.from_sources,
            requires=tuple(requires.get(concept.id or 0, ())),
        )
        for concept in concepts
    }
    return Tree(approved_themes, approved, draft)


async def create_ingestion(
    session: AsyncSession, subject_id: int, source_id: int
) -> Ingestion:
    ingestion = Ingestion(subject_id=subject_id, source_id=source_id)
    if await _is_in_subject(session, ingestion):
        raise IngestionStateError("The subject already has this document.")
    await session.merge(SubjectSource(subject_id=subject_id, source_id=source_id))
    session.add(ingestion)
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        if isinstance(error.orig, ForeignKeyViolation):
            raise IngestionStateError(
                "The subject or the source was deleted."
            ) from error
        raise IngestionStateError(
            "The subject has an open ingestion. Approve or reject it first."
        ) from error
    return ingestion


async def _is_in_subject(session: AsyncSession, ingestion: Ingestion) -> bool:
    """An ingestion of the document into the subject exists that was not rejected."""
    rows = await session.exec(
        select(Ingestion.id).where(
            Ingestion.subject_id == ingestion.subject_id,
            Ingestion.source_id == ingestion.source_id,
            Ingestion.step != IngestionStep.REJECTED,
        )
    )
    return rows.first() is not None


def start(ingestion_id: int) -> None:
    previous = _tasks.get(ingestion_id)

    async def run_after_previous() -> None:
        if previous:
            await asyncio.wait([previous])
        await run(ingestion_id)

    def forget(task: asyncio.Task[None]) -> None:
        if _tasks.get(ingestion_id) is task:
            del _tasks[ingestion_id]

    task = asyncio.create_task(run_after_previous())
    _tasks[ingestion_id] = task
    task.add_done_callback(forget)


async def start_interrupted() -> None:
    async with new_session() as session:
        ids = await session.exec(
            select(Ingestion.id).where(
                col(Ingestion.step).in_(WORK_STEPS), col(Ingestion.error).is_(None)
            )
        )
        for ingestion_id in ids:
            if ingestion_id:
                start(ingestion_id)


async def stop(*ingestion_ids: int) -> None:
    tasks = [_tasks[key] for key in ingestion_ids or list(_tasks) if key in _tasks]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def run(ingestion_id: int) -> None:
    """Do all steps until the user must decide, or until the ingestion is complete."""
    async with get_engine().connect() as connection:
        # The lock prevents a second run in a different process.
        locked = await connection.scalar(
            select(func.pg_try_advisory_lock(LOCK_CLASS, ingestion_id))
        )
        await connection.commit()
        try:
            if locked:
                await _run_steps(ingestion_id)
            else:
                logger.info("A different process runs ingestion %d.", ingestion_id)
        except PAUSE_ERRORS as error:
            logger.warning("Ingestion %d is paused: %s", ingestion_id, error)
            await _save_error(ingestion_id, str(error))
        except Exception:
            if await when_available(lambda: exists(Ingestion, ingestion_id)):
                logger.exception("Ingestion %d is paused", ingestion_id)
                message = "Unexpected error. See the backend log."
                await _save_error(ingestion_id, message)
            else:
                logger.info("Ingestion %d was deleted during its work", ingestion_id)
        finally:
            try:
                await connection.execute(
                    select(func.pg_advisory_unlock(LOCK_CLASS, ingestion_id))
                )
            except SQLAlchemyError:
                # The end of the connection also releases the lock.
                await connection.invalidate()


async def _run_steps(ingestion_id: int) -> None:
    while True:
        async with new_session() as session:
            ingestion = await session.get_one(Ingestion, ingestion_id)
            subject = await session.get_one(Subject, ingestion.subject_id)
        if ingestion.step == IngestionStep.READING:
            await _read(ingestion, subject)
        elif ingestion.step == IngestionStep.CONDENSING:
            await _revise(ingestion, subject, ingestion.max_concepts)
        elif ingestion.step == IngestionStep.EXERCISES:
            failed = await write_missing(ingestion.subject_id)
            error = f"Missing content for: {', '.join(failed)}" if failed else None
            await add_missing_icons(ingestion.subject_id)
            await _change(
                ingestion_id, ingestion.step, step=IngestionStep.DONE, error=error
            )
        else:
            return


async def _change(
    ingestion_id: int, expected_step: IngestionStep, **values: object
) -> None:
    """Change the row, but not if the user rejected the ingestion."""
    async with new_session() as session:
        await session.exec(
            update(Ingestion)
            .where(
                col(Ingestion.id) == ingestion_id,
                col(Ingestion.step) == expected_step,
            )
            .values(**values)
        )
        await session.commit()


async def _save_error(ingestion_id: int, error: str) -> None:
    async def save() -> None:
        async with new_session() as session:
            await session.exec(
                update(Ingestion)
                .where(col(Ingestion.id) == ingestion_id)
                .values(error=error)
            )
            await session.commit()

    await when_available(save)


async def _save_pages(
    ingestion_id: int, pages: Sequence[tuple[Page, PageResult | Exception]]
) -> None:
    async with new_session() as session:
        for page, result in pages:
            row = await session.get_one(IngestionPage, (ingestion_id, _id(page.part)))
            if isinstance(result, Exception):
                row.error = str(result)
            else:
                row.result = result
        await session.commit()


async def _read(ingestion: Ingestion, subject: Subject) -> None:
    ingestion_id = _id(ingestion)
    await ensure_parts(ingestion.source_id)
    async with new_session() as session:
        source = await session.get_one(Source, ingestion.source_id)
        parts = list(
            await session.exec(
                select(SourcePart)
                .where(SourcePart.source_id == ingestion.source_id)
                .options(defer(SourcePart.embedding))  # ty: ignore[invalid-argument-type]
                .order_by(col(SourcePart.page_number))
            )
        )
        images = list(
            await session.exec(
                select(SourceImage)
                .join(SourcePart)
                .where(SourcePart.source_id == ingestion.source_id)
                .order_by(col(SourceImage.id))
            )
        )
        states = {
            state.source_part_id: state
            for state in await session.exec(
                select(IngestionPage).where(IngestionPage.ingestion_id == ingestion_id)
            )
        }
        for part in parts:
            if _id(part) not in states:
                state = IngestionPage(
                    ingestion_id=ingestion_id, source_part_id=_id(part)
                )
                states[_id(part)] = state
                session.add(state)
        await session.commit()
        tree = await load_tree(session, ingestion.subject_id, ingestion.draft)
        vectors = await _approved_vectors(session, ingestion.subject_id)

    document = make_pages(parts, images)

    async def read(
        pages: list[Page],
    ) -> Sequence[tuple[Page, PageResult | Exception]]:
        saved = [states[_id(page.part)].result for page in pages]
        if None not in saved:
            return [
                (page, result)
                for page, result in zip(pages, saved, strict=True)
                if result
            ]
        try:
            results = await extract(subject, make_group(source.title, document, pages))
        except PAGE_ERRORS as error:
            if len(pages) == 1:
                return [(pages[0], error)]
            middle = len(pages) // 2
            return [*await read(pages[:middle]), *await read(pages[middle:])]
        found = list(zip(pages, results, strict=True))
        await _save_pages(ingestion_id, found)
        return found

    has_result = any(states[_id(part)].in_draft and part.text for part in parts)
    failures: list[Exception] = []

    async def fail(page: Page, error: Exception) -> None:
        logger.warning("Page %d failed: %s", page.part.page_number, error)
        failures.append(error)
        await _save_pages(ingestion_id, [(page, error)])
        if len(failures) >= MAX_FAILURES and not has_result:
            raise failures[0]

    save_lock = asyncio.Lock()
    added: list[Page] = []

    async def add(batch: list[tuple[Page, PageResult]]) -> None:
        nonlocal has_result
        result = PageResult(
            concepts=tuple(item for _, found in batch for item in found.concepts),
            exercises=tuple(item for _, found in batch for item in found.exercises),
        )
        if _items(result):
            try:
                similar = await _similar(tree, result, vectors)
                size = sum(len(page.part.text) for page, _ in batch)
                tree.draft = await add_pages(
                    subject, tree, result, similar, best_tree_size(size)
                )
            except PAGE_ERRORS as error:
                if len(batch) == 1:
                    await fail(batch[0][0], error)
                    return
                middle = len(batch) // 2
                await add(batch[:middle])
                await add(batch[middle:])
                return
        added.extend(page for page, _ in batch)
        async with save_lock, new_session() as session:
            row = await session.get_one(Ingestion, ingestion_id)
            # The draft can contain pages of a section that waits for the lock.
            row.draft = tree.draft
            in_draft = [_id(page.part) for page in added]
            await session.exec(
                update(IngestionPage)
                .where(
                    col(IngestionPage.ingestion_id) == ingestion_id,
                    col(IngestionPage.source_part_id).in_(in_draft),
                )
                .values(in_draft=True)
            )
            await session.commit()
        has_result = has_result or any(page.part.text for page, _ in batch)
        logger.info(
            "%d of %d pages: %d new concepts in the draft",
            len(added),
            len(waiting),
            len(tree.draft.concepts),
        )

    waiting = [
        page
        for page in document
        if not (state := states[_id(page.part)]).in_draft and not state.error
    ]
    groups = [
        pages
        for _, run in groupby(
            waiting, key=lambda page: states[_id(page.part)].result is None
        )
        for pages in split_pages(list(run))
    ]
    count = max(1, min(MAX_SECTIONS, len(groups) // MIN_SECTION_GROUPS))
    size = max(1, ceil(len(groups) / count))
    reads = [asyncio.get_running_loop().create_future() for _ in groups]

    async def read_group(index: int) -> None:
        reads[index].set_result(await read(groups[index]))

    async def add_section(indexes: Iterable[int]) -> None:
        batch: list[tuple[Page, PageResult]] = []
        items = 0
        for index in indexes:
            for page, result in await reads[index]:
                if isinstance(result, Exception):
                    await fail(page, result)
                    continue
                if items + _items(result) > BATCH_ITEMS and batch:
                    await add(batch)
                    batch, items = [], 0
                batch.append((page, result))
                items += _items(result)
        if batch:
            await add(batch)

    sections = [
        asyncio.create_task(add_section(indexes))
        for indexes in batched(range(len(groups)), size, strict=False)
    ]
    # The first groups of all sections are read first.
    order = sorted(range(len(groups)), key=lambda index: index % size)
    tasks = [asyncio.create_task(for_each(read_group, order)), *sections]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    if failures and not has_result:
        # The cause is probably the configuration, not the pages.
        raise failures[0]
    ingestion.draft = tree.draft
    await _revise(ingestion, subject)


async def _revise(
    ingestion: Ingestion, subject: Subject, max_concepts: int | None = None
) -> None:
    async with new_session() as session:
        tree = await load_tree(session, ingestion.subject_id, ingestion.draft)
        pages = (
            await session.exec(
                select(SourcePart.page_number, SourcePart.text)
                .where(SourcePart.source_id == ingestion.source_id)
                .order_by(col(SourcePart.page_number))
            )
        ).all()
    draft, error = ingestion.draft, None
    if draft.concepts and (
        len(draft.concepts) > max_concepts if max_concepts else not draft.revised
    ):
        try:
            best_size = best_tree_size(sum(len(text) for _, text in pages))
            draft = await revise(subject, tree, best_size, max_concepts)
        except PAGE_ERRORS as problem:
            logger.warning("The revision failed: %s", problem)
            error = f"The revision of the draft failed: {problem}"
        else:
            tree.draft = draft
            if draft.concepts:
                try:
                    tree.draft = await arrange_themes(
                        subject, tree, describe_headings(pages)
                    )
                except PAGE_ERRORS as problem:
                    logger.warning("The draft keeps its themes: %s", problem)
            tree.draft = tree.draft.model_copy(update={"revised": True})
            await _change(_id(ingestion), ingestion.step, draft=tree.draft)
    await _write_descriptions(ingestion, subject, tree)
    await _change(
        _id(ingestion),
        ingestion.step,
        step=IngestionStep.REVIEW,
        draft=tree.draft,
        error=error,
    )


async def _write_descriptions(
    ingestion: Ingestion, subject: Subject, tree: Tree
) -> None:
    draft = tree.draft
    changed = draft.concepts | {
        key: tree.concepts[key]
        for key, edit in draft.edits.items()
        if edit.description and edit.references
    }
    async with new_session() as session:
        texts = dict(
            (
                await session.exec(
                    select(SourcePart.id, SourcePart.text).where(
                        SourcePart.source_id == ingestion.source_id
                    )
                )
            ).all()
        )
        captions = dict(
            (
                await session.exec(
                    select(SourceImage.id, SourceImage.caption)
                    .join(SourcePart)
                    .where(SourcePart.source_id == ingestion.source_id)
                )
            ).all()
        )

    def passage(reference: DraftReference) -> str:
        if reference.source_image_id:
            return f"Image: {captions[reference.source_image_id] or 'no caption'}"
        start = reference.start or 0
        return texts[reference.source_part_id][start : start + (reference.length or 0)]

    glossary = make_glossary(tree.concepts)

    async def write(key: str, concept: DraftConcept) -> tuple[str, str | None]:
        try:
            return key, await write_description(
                subject,
                glossary,
                concept,
                tree.approved.get(key),
                [passage(reference) for reference in concept.references],
            )
        except PAGE_ERRORS as error:
            logger.warning("%s keeps its description: %s", concept.title, error)
            return key, None

    tasks = [
        asyncio.create_task(write(key, concept))
        for key, concept in changed.items()
        if concept.from_sources and key not in draft.written
    ]
    try:
        async for task in asyncio.as_completed(tasks):
            key, description = await task
            if description:
                tree.set_description(key, description)
                await _change(_id(ingestion), ingestion.step, draft=tree.draft)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _items(result: PageResult) -> int:
    return len(result.concepts) + len(result.exercises)


def _concept_text(title: str, description: str) -> str:
    return f"{title}: {description}"


async def _approved_vectors(
    session: AsyncSession, subject_id: int
) -> dict[str, list[float]]:
    rows = await session.exec(
        select(Concept)
        .join(Theme)
        .where(Theme.subject_id == subject_id, col(Concept.embedding).is_not(None))
    )
    return {
        _concept_text(row.title, row.description): list(row.embedding)
        for row in rows
        if row.embedding is not None
    }


async def _similar(
    tree: Tree, page: PageResult, vectors: dict[str, list[float]]
) -> list[str]:
    """Find the concepts of the tree that are most similar to the page concepts."""
    texts = {
        key: _concept_text(concept.title, concept.description)
        for key, concept in tree.concepts.items()
    }
    queries = [_concept_text(item.title, item.description) for item in page.concepts]
    if not texts or not queries:
        return []
    missing = sorted({*texts.values(), *queries} - vectors.keys())
    vectors.update(zip(missing, await embed(missing), strict=True))

    def cosine(a: list[float], b: list[float]) -> float:
        return sumprod(a, b) / (sqrt(sumprod(a, a) * sumprod(b, b)) or 1)

    ranked = [
        sorted(texts, key=lambda key: -cosine(vectors[query], vectors[texts[key]]))
        for query in queries
    ]
    best = [key for row in zip(*ranked, strict=True) for key in row]
    limit = min(MAX_SIMILAR, SIMILAR_PER_CONCEPT * len(queries))
    return list(dict.fromkeys(best))[:limit]


def _id(row: Ingestion | SourcePart | Theme | Concept | Exercise) -> int:
    if row.id is None:
        raise ValueError("The row is not in the database.")
    return row.id


async def _lock(
    session: AsyncSession, ingestion_id: int, *steps: IngestionStep
) -> Ingestion:
    # The session can contain the row from before the lock.
    ingestion = await session.get_one(
        Ingestion, ingestion_id, populate_existing=True, with_for_update=True
    )
    if ingestion.step not in steps:
        raise IngestionStateError(f"The ingestion is in the step {ingestion.step}.")
    return ingestion


async def condense(
    session: AsyncSession, ingestion_id: int, max_concepts: int
) -> Ingestion:
    ingestion = await _lock(session, ingestion_id, IngestionStep.REVIEW)
    ingestion.step = IngestionStep.CONDENSING
    ingestion.max_concepts = max_concepts
    ingestion.error = None
    await session.commit()
    return ingestion


async def reject(session: AsyncSession, ingestion_id: int) -> Ingestion:
    await _lock(session, ingestion_id, *OPEN_STEPS)
    await session.rollback()
    await stop(ingestion_id)
    ingestion = await _lock(session, ingestion_id, *OPEN_STEPS)
    ingestion.step = IngestionStep.REJECTED
    if not await _is_in_subject(session, ingestion):
        await session.exec(
            delete(SubjectSource).where(
                col(SubjectSource.subject_id) == ingestion.subject_id,
                col(SubjectSource.source_id) == ingestion.source_id,
            )
        )
    await session.commit()
    return ingestion


async def resume(session: AsyncSession, ingestion_id: int) -> Ingestion:
    """Continue a paused ingestion, or read the failed pages again."""
    ingestion = await _lock(session, ingestion_id, IngestionStep.REVIEW, *WORK_STEPS)
    failed_pages = (
        await session.exec(
            select(IngestionPage).where(
                IngestionPage.ingestion_id == ingestion_id,
                col(IngestionPage.error).is_not(None),
            )
        )
    ).all()
    if ingestion.step == IngestionStep.REVIEW:
        if not failed_pages:
            raise IngestionStateError("The ingestion has no failed pages.")
        ingestion.step = IngestionStep.READING
    for page in failed_pages:
        page.error = None
    ingestion.error = None
    await session.commit()
    return ingestion


async def approve(session: AsyncSession, ingestion_id: int) -> Ingestion:
    """Write the draft to the tables of the subject in one transaction."""
    ingestion = await session.get_one(Ingestion, ingestion_id)
    draft = ingestion.draft
    tree = await load_tree(session, ingestion.subject_id, draft)
    await session.rollback()
    changed = {key: tree.concepts[key] for key in (*draft.concepts, *draft.edits)}
    texts = [_concept_text(item.title, item.description) for item in changed.values()]
    with priority.set(Priority.LEARNER):
        vectors = dict(zip(changed, await embed(texts), strict=True))

    ingestion = await _lock(session, ingestion_id, IngestionStep.REVIEW)
    if ingestion.draft != draft:
        raise IngestionStateError("The draft changed at the same time.")
    ids = {key: int(key[1:]) for key in (*tree.approved_themes, *tree.approved)}
    for position, (key, title) in enumerate(
        draft.themes.items(), len(tree.approved_themes)
    ):
        theme = Theme(subject_id=ingestion.subject_id, title=title, position=position)
        session.add(theme)
        await session.flush()
        ids[key] = _id(theme)
    for key, item in changed.items():
        if key in draft.concepts:
            concept = Concept(theme_id=ids[item.theme], title="", description="")
            session.add(concept)
        else:
            concept = await session.get_one(Concept, ids[key])
        concept.title = item.title
        concept.description = item.description
        concept.from_sources = item.from_sources
        concept.embedding = vectors[key]
        if key in draft.edits and item.from_sources and item.references:
            concept.new_information = True
        await session.flush()
        ids[key] = _id(concept)
        session.add_all(
            _reference(reference, concept_id=ids[key]) for reference in item.references
        )
    for key, item in (draft.concepts | draft.edits).items():
        for required in item.requires:
            await add_requirement(session, ids[key], ids[required])
    for item in draft.exercises:
        exercise = Exercise(
            concept_id=ids[item.concept],
            difficulty=item.difficulty,
            question=item.question,
        )
        session.add(exercise)
        await session.flush()
        session.add_all(
            _reference(reference, exercise_id=_id(exercise))
            for reference in item.references
        )
    ingestion.step = IngestionStep.EXERCISES
    ingestion.error = None
    await session.commit()
    return ingestion


def _reference(
    reference: DraftReference,
    *,
    concept_id: int | None = None,
    exercise_id: int | None = None,
) -> SourceReference:
    return SourceReference(
        concept_id=concept_id,
        exercise_id=exercise_id,
        **reference.model_dump(exclude={"page_number"}),
    )
