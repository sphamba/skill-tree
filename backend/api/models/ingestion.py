from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import Field as ContentField
from sqlalchemy import DateTime, Index, false, text
from sqlmodel import Field, SQLModel

from api.models.exercise import Question
from api.models.types import (
    Content,
    Text,
    ValidatedJSON,
    enum_type,
    primary_key,
)


class IngestionStep(StrEnum):
    READING = "reading"
    REVIEW = "review"
    CONDENSING = "condensing"
    EXERCISES = "exercises"
    DONE = "done"
    REJECTED = "rejected"


OPEN_STEPS = (IngestionStep.READING, IngestionStep.REVIEW, IngestionStep.CONDENSING)


class DraftReference(Content):
    """A text range of a source part, or a source image."""

    page_number: int
    source_part_id: int | None = None
    start: int | None = None
    length: int | None = None
    source_image_id: int | None = None


class FoundConcept(Content):
    """A concept in the text of one page. The required concepts are titles."""

    title: Text
    description: Text
    theme: Text
    explained: bool
    requires: tuple[str, ...] = ()
    references: Annotated[tuple[DraftReference, ...], ContentField(min_length=1)]


class DraftExercise(Content):
    concept: Text
    difficulty: Annotated[int, ContentField(ge=1, le=5)]
    question: Question
    references: Annotated[tuple[DraftReference, ...], ContentField(min_length=1)]


class PageResult(Content):
    concepts: tuple[FoundConcept, ...] = ()
    exercises: tuple[DraftExercise, ...] = ()


class DraftConcept(Content):
    title: Text
    description: Text
    theme: str
    from_sources: bool
    requires: tuple[str, ...] = ()
    references: tuple[DraftReference, ...] = ()


class ConceptEdit(Content):
    """The changes to an approved concept. An empty field changes nothing."""

    title: Text | None = None
    description: Text | None = None
    from_sources: bool = False
    requires: tuple[str, ...] = ()
    references: tuple[DraftReference, ...] = ()


class Draft(Content):
    """The proposed changes to a subject.

    The keys of approved themes and concepts are t and c with the database id, for
    example c42. The keys of new ones start with nt and nc.
    """

    themes: dict[str, Text] = {}
    concepts: dict[str, DraftConcept] = {}
    edits: dict[str, ConceptEdit] = {}
    exercises: tuple[DraftExercise, ...] = ()
    last_key: int = 0
    revised: bool = False
    """The last revision is done, and no page changed the draft after it."""
    written: tuple[str, ...] = ()
    """The keys of the concepts and edits with a final description."""


class Ingestion(SQLModel, table=True):
    """The import of one source into one subject.

    An error in the review step is a remark. In the other steps, it means that the
    ingestion is paused.
    """

    __table_args__ = (
        Index(
            "uq_ingestion_one_open_per_subject",
            "subject_id",
            unique=True,
            postgresql_where=text("step IN ('reading', 'review', 'condensing')"),
        ),
    )

    id: int | None = primary_key()
    subject_id: int = Field(foreign_key="subject.id", ondelete="CASCADE", index=True)
    source_id: int = Field(foreign_key="source.id", ondelete="CASCADE", index=True)
    step: IngestionStep = Field(
        default=IngestionStep.READING, sa_type=enum_type(IngestionStep, "step")
    )
    error: str | None = None
    max_concepts: int | None = None
    draft: Draft = Field(default=Draft(), sa_type=ValidatedJSON(Draft))
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_type=DateTime(timezone=True),
    )


class IngestionPage(SQLModel, table=True):
    __tablename__ = "ingestion_page"

    ingestion_id: int = Field(
        foreign_key="ingestion.id", ondelete="CASCADE", primary_key=True
    )
    source_part_id: int = Field(
        foreign_key="source_part.id", ondelete="CASCADE", primary_key=True, index=True
    )
    result: PageResult | None = Field(default=None, sa_type=ValidatedJSON(PageResult))
    in_draft: bool = Field(default=False, sa_column_kwargs={"server_default": false()})
    error: str | None = None
