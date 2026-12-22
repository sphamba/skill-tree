from collections.abc import Sequence
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, status
from pydantic import BaseModel, PositiveInt
from sqlmodel import and_, case, col, func, select

from api.db import SessionDep
from api.models import (
    Concept,
    Ingestion,
    IngestionPage,
    Lesson,
    Source,
    SourcePart,
    Subject,
    Theme,
)
from api.models.ingestion import Draft, DraftConcept, IngestionStep
from api.services import ingestion as service
from api.services import sources
from api.services.content import present_work
from api.services.conversion import PageState
from api.services.writer import Work, WorkState

router = APIRouter(prefix="/ingestions", tags=["ingestions"])

IS_READY = and_(col(Concept.content_request).is_(None), col(Lesson.id).is_not(None))
IS_FAILED = and_(
    col(Concept.content_request).is_not(None), col(Concept.content_error).is_not(None)
)


class IngestionInput(BaseModel):
    subject_id: int
    source_id: int


class IngestionSummary(BaseModel):
    id: int
    subject_id: int
    source_id: int
    step: IngestionStep
    error: str | None
    pages: int
    pages_done: int
    pages_failed: int
    concepts: int
    """The concepts of the subject that the sources explain. They get a lesson."""
    concepts_ready: int
    """The concepts with a complete lesson and exercises."""
    concepts_failed: int


class FailedPage(BaseModel):
    page_number: int
    error: str


class IngestionDetails(IngestionSummary):
    failed_pages: list[FailedPage]
    draft: Draft
    approved: dict[str, DraftConcept]
    """The current values of the approved concepts that the draft changes."""


class IngestionProgress(BaseModel):
    activity: sources.Activity
    pages: str
    """The state of each page, in the sequence of the pages: w (waits), c (converted),
    p (prepared), r (read), d (in the draft) or f (failed). It is empty if the number
    of pages is not known."""


class ConceptContent(BaseModel):
    id: int
    title: str
    state: WorkState
    diagrams: int
    """The number of diagrams in the new lesson. It is 0 before their state."""
    diagrams_done: int


class ThemeContent(BaseModel):
    id: int
    title: str
    concepts: list[ConceptContent]


async def summaries(
    session: SessionDep, ingestions: Sequence[Ingestion]
) -> list[IngestionSummary]:
    pages = {
        ingestion_id: {"pages": count, "pages_done": done, "pages_failed": failed}
        for ingestion_id, count, done, failed in await session.exec(
            select(
                IngestionPage.ingestion_id,
                func.count(),
                func.count().filter(col(IngestionPage.in_draft)),
                func.count(col(IngestionPage.error)),
            )
            .where(
                col(IngestionPage.ingestion_id).in_(
                    [ingestion.id for ingestion in ingestions]
                )
            )
            .group_by(col(IngestionPage.ingestion_id))
        )
    }
    concepts = {
        subject_id: {
            "concepts": count,
            "concepts_ready": ready,
            "concepts_failed": failed,
        }
        for subject_id, count, ready, failed in await session.exec(
            select(
                Theme.subject_id,
                func.count(),
                func.count().filter(IS_READY),
                func.count().filter(IS_FAILED),
            )
            .join(Concept)
            .outerjoin(Lesson)
            .where(
                col(Concept.from_sources),
                col(Theme.subject_id).in_(
                    {ingestion.subject_id for ingestion in ingestions}
                ),
            )
            .group_by(col(Theme.subject_id))
        )
    }
    no_pages = {"pages": 0, "pages_done": 0, "pages_failed": 0}
    no_concepts = {"concepts": 0, "concepts_ready": 0, "concepts_failed": 0}
    return [
        IngestionSummary(
            **ingestion.model_dump(
                include={"id", "subject_id", "source_id", "step", "error"}
            ),
            **pages.get(ingestion.id or 0, no_pages),
            **concepts.get(ingestion.subject_id, no_concepts),
        )
        for ingestion in ingestions
    ]


async def summary(session: SessionDep, ingestion: Ingestion) -> IngestionSummary:
    [result] = await summaries(session, [ingestion])
    return result


async def require(session: SessionDep, table: type, key: int) -> None:
    if await session.get(table, key) is None:
        name = table.__name__.lower()
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"This {name} does not exist. It was possibly deleted or replaced.",
        )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_ingestion(
    session: SessionDep, data: IngestionInput
) -> IngestionSummary:
    await require(session, Subject, data.subject_id)
    await require(session, Source, data.source_id)
    ingestion = await service.create_ingestion(session, data.subject_id, data.source_id)
    result = await summary(session, ingestion)
    service.start(result.id)
    return result


@router.get("")
async def list_ingestions(session: SessionDep) -> list[IngestionSummary]:
    rows = await session.exec(select(Ingestion).order_by(col(Ingestion.id).desc()))
    return await summaries(session, rows.all())


@router.get("/{ingestion_id}")
async def read_ingestion(session: SessionDep, ingestion_id: int) -> IngestionDetails:
    await require(session, Ingestion, ingestion_id)
    ingestion = await session.get_one(Ingestion, ingestion_id)
    pages = (
        await session.exec(
            select(IngestionPage, SourcePart.page_number)
            .join(SourcePart)
            .where(IngestionPage.ingestion_id == ingestion_id)
            .order_by(col(SourcePart.page_number))
        )
    ).all()
    tree = await service.load_tree(session, ingestion.subject_id, ingestion.draft)
    return IngestionDetails(
        **(await summary(session, ingestion)).model_dump(),
        failed_pages=[
            FailedPage(page_number=number, error=page.error)
            for page, number in pages
            if page.error
        ],
        draft=ingestion.draft,
        approved={
            key: tree.approved[key]
            for key in ingestion.draft.edits
            if key in tree.approved
        },
    )


@router.get("/{ingestion_id}/progress")
async def read_progress(session: SessionDep, ingestion_id: int) -> IngestionProgress:
    """The progress of the first step: the preparation and the reading."""
    await require(session, Ingestion, ingestion_id)
    ingestion = await session.get_one(Ingestion, ingestion_id)
    preparation = sources.preparation(ingestion.source_id)
    rows = (
        await session.exec(
            select(
                SourcePart.page_number,
                IngestionPage.error,
                IngestionPage.in_draft,
                col(IngestionPage.result).is_not(None),
            )
            .outerjoin(
                IngestionPage,
                and_(
                    col(IngestionPage.source_part_id) == col(SourcePart.id),
                    col(IngestionPage.ingestion_id) == ingestion_id,
                ),
            )
            .where(SourcePart.source_id == ingestion.source_id)
        )
    ).all()
    if not rows:
        return IngestionProgress(
            activity=preparation.activity, pages="".join(preparation.pages)
        )
    # The conversion can skip a page.
    pages = [PageState.FAILED] * max(number for number, *_ in rows)
    for number, error, in_draft, has_result in rows:
        if not error:
            pages[number - 1] = (
                PageState.IN_DRAFT
                if in_draft
                else PageState.READ
                if has_result
                else PageState.PREPARED
            )
    started = any(in_draft is not None for _, _, in_draft, _ in rows)
    return IngestionProgress(
        activity=sources.Activity.READING if started else preparation.activity,
        pages="".join(pages),
    )


@router.get("/{ingestion_id}/content")
async def read_content_progress(
    session: SessionDep, ingestion_id: int
) -> list[ThemeContent]:
    """The progress of the last step: the lessons and exercises of each concept."""
    await require(session, Ingestion, ingestion_id)
    ingestion = await session.get_one(Ingestion, ingestion_id)
    themes: dict[int, ThemeContent] = {}
    state = case((IS_READY, WorkState.READY), (IS_FAILED, WorkState.FAILED))
    for theme, concept_id, title, end in await session.exec(
        select(Theme, Concept.id, Concept.title, state)
        .join(Concept)
        .outerjoin(Lesson)
        .where(Theme.subject_id == ingestion.subject_id, col(Concept.from_sources))
        .order_by(col(Theme.position), col(Theme.id), col(Concept.id))
    ):
        work = Work(end) if end else present_work(concept_id)
        themes.setdefault(
            theme.id, ThemeContent(id=theme.id, title=theme.title, concepts=[])
        ).concepts.append(ConceptContent(id=concept_id, title=title, **asdict(work)))
    return list(themes.values())


@router.post("/{ingestion_id}/condense")
async def condense(
    session: SessionDep,
    ingestion_id: int,
    max_concepts: Annotated[PositiveInt, Body(embed=True)],
) -> IngestionSummary:
    """Merge and remove new concepts until the draft has the maximum number."""
    await require(session, Ingestion, ingestion_id)
    ingestion = await service.condense(session, ingestion_id, max_concepts)
    service.start(ingestion_id)
    return await summary(session, ingestion)


@router.post("/{ingestion_id}/resume")
async def resume(session: SessionDep, ingestion_id: int) -> IngestionSummary:
    """Continue a paused ingestion, or read the failed pages again."""
    await require(session, Ingestion, ingestion_id)
    ingestion = await service.resume(session, ingestion_id)
    service.start(ingestion_id)
    return await summary(session, ingestion)


@router.post("/{ingestion_id}/approve")
async def approve(session: SessionDep, ingestion_id: int) -> IngestionSummary:
    """Add the draft to the subject, and start to write its lessons and exercises."""
    await require(session, Ingestion, ingestion_id)
    ingestion = await service.approve(session, ingestion_id)
    service.start(ingestion_id)
    return await summary(session, ingestion)


@router.post("/{ingestion_id}/reject")
async def reject(session: SessionDep, ingestion_id: int) -> IngestionSummary:
    await require(session, Ingestion, ingestion_id)
    ingestion = await service.reject(session, ingestion_id)
    return await summary(session, ingestion)
