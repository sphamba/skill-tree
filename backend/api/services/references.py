from collections import defaultdict
from collections.abc import Collection
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.orm import defer
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import Select

from api.models import Source, SourceImage, SourcePart, SourceReference
from api.models.types import Box


class Reference(BaseModel):
    """A passage or an image of a source page, with the boxes to highlight."""

    source_id: int
    source_title: str
    source_part_id: int
    page_number: int
    source_image_id: int | None
    text: str | None
    """The text of the passage, or the caption of the image."""
    boxes: list[Box]


def select_passages() -> Select[SourceReference, SourcePart, SourceImage]:
    """The references with their pages. The image is None for a text range."""
    return (
        select(SourceReference, SourcePart, SourceImage)
        .outerjoin(
            SourceImage, col(SourceReference.source_image_id) == col(SourceImage.id)
        )
        .join(
            SourcePart,
            col(SourcePart.id)
            == func.coalesce(
                SourceReference.source_part_id, SourceImage.source_part_id
            ),
        )
        .options(defer(SourcePart.embedding))  # ty: ignore[invalid-argument-type]
    )


def passage_text(reference: SourceReference, part: SourcePart) -> str:
    start = reference.start or 0
    return part.text[start : start + (reference.length or 0)]


def copy_reference(reference: SourceReference, **owner: int | None) -> SourceReference:
    """Return a reference of a different item to the same passage or image."""
    target = {"source_part_id", "start", "length", "source_image_id"}
    return SourceReference(**owner, **reference.model_dump(include=target))


async def load_references(
    session: AsyncSession,
    owner: Literal["concept_id", "lesson_page_id", "exercise_id"],
    ids: Collection[int],
) -> dict[int, list[Reference]]:
    """Return the references of each concept, lesson page or exercise."""
    owner_column = col(getattr(SourceReference, owner))
    passages = (
        await session.exec(
            select_passages()
            .where(owner_column.in_(ids))
            .order_by(col(SourceReference.id))
        )
    ).all()
    source_ids = {part.source_id for _, part, _ in passages}
    titles = dict(
        (
            await session.exec(
                select(Source.id, Source.title).where(col(Source.id).in_(source_ids))
            )
        ).all()
    )
    references = defaultdict(list)
    for reference, part, image in passages:
        if image:
            text, boxes = image.caption, [image.box]
        else:
            text = passage_text(reference, part)
            start = reference.start or 0
            end = start + (reference.length or 0)
            boxes = [
                block.box
                for block in part.text_boxes
                if block.start < end and block.end > start
            ]
        references[getattr(reference, owner)].append(
            Reference(
                source_id=part.source_id,
                source_title=titles[part.source_id],
                source_part_id=part.id,  # ty: ignore[invalid-argument-type]
                page_number=part.page_number,
                source_image_id=reference.source_image_id,
                text=text,
                boxes=boxes,
            )
        )
    return references
