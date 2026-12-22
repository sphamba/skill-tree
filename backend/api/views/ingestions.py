from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, status
from pydantic import BaseModel, PositiveInt
from sqlmodel import col, select

from api.db import SessionDep
from api.models import Ingestion, IngestionPage, Source, SourcePart, Subject
from api.models.ingestion import Draft, DraftConcept, IngestionStep
from api.services import ingestion as service
from api.services.orchestrator import load_tree

router = APIRouter(prefix="/ingestions", tags=["ingestions"])


class IngestionInput(BaseModel):
    subject_id: int
    source_id: int


class IngestionSummary(BaseModel):
    id: int
    subject_id: int
    source_id: int
    step: IngestionStep
    error: str | None


class FailedPage(BaseModel):
    page_number: int
    error: str


class IngestionDetails(IngestionSummary):
    pages: int
    pages_done: int
    failed_pages: list[FailedPage]
    draft: Draft
    approved: dict[str, DraftConcept]
    """The current values of the approved concepts that the draft changes."""


def summary(ingestion: Ingestion) -> IngestionSummary:
    return IngestionSummary.model_validate(ingestion, from_attributes=True)


async def require(session: SessionDep, table: type, key: int) -> None:
    if await session.get(table, key) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{table.__name__} not found")


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_ingestion(
    session: SessionDep, data: IngestionInput
) -> IngestionSummary:
    await require(session, Subject, data.subject_id)
    await require(session, Source, data.source_id)
    ingestion = await service.create_ingestion(session, data.subject_id, data.source_id)
    result = summary(ingestion)
    service.start(result.id)
    return result


@router.get("")
async def list_ingestions(session: SessionDep) -> list[IngestionSummary]:
    rows = await session.exec(select(Ingestion).order_by(col(Ingestion.id).desc()))
    return [summary(row) for row in rows]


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
    tree = await load_tree(session, ingestion.subject_id, ingestion.draft)
    return IngestionDetails(
        **summary(ingestion).model_dump(),
        pages=len(pages),
        pages_done=sum(page.in_draft for page, _ in pages),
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
    return summary(ingestion)


@router.post("/{ingestion_id}/resume")
async def resume(session: SessionDep, ingestion_id: int) -> IngestionSummary:
    """Continue a paused ingestion, or read the failed pages again."""
    await require(session, Ingestion, ingestion_id)
    ingestion = await service.resume(session, ingestion_id)
    service.start(ingestion_id)
    return summary(ingestion)


@router.post("/{ingestion_id}/approve")
async def approve(session: SessionDep, ingestion_id: int) -> IngestionSummary:
    """Add the draft to the subject, and start to generate the missing exercises."""
    await require(session, Ingestion, ingestion_id)
    ingestion = await service.approve(session, ingestion_id)
    service.start(ingestion_id)
    return summary(ingestion)


@router.post("/{ingestion_id}/reject")
async def reject(session: SessionDep, ingestion_id: int) -> IngestionSummary:
    await require(session, Ingestion, ingestion_id)
    return summary(await service.reject(session, ingestion_id))
