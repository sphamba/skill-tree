from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, UniqueConstraint
from sqlmodel import Field, SQLModel

from api.models.types import Box, Content, ValidatedJSON, embedding, primary_key


class SourceKind(StrEnum):
    DOCUMENT = "document"
    IMAGE = "image"


class TextBox(Content):
    """The position on the page of the characters from start to end (not included)."""

    start: int
    end: int
    box: Box


class Source(SQLModel, table=True):
    id: int | None = primary_key()
    title: str
    kind: SourceKind = Field(
        sa_type=Enum(
            SourceKind,
            name="kind",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda kinds: [kind.value for kind in kinds],
        )
    )
    file_path: str
    media_type: str
    sha256: str = Field(unique=True)


class SubjectSource(SQLModel, table=True):
    __tablename__ = "subject_source"

    subject_id: int = Field(
        foreign_key="subject.id", ondelete="CASCADE", primary_key=True
    )
    source_id: int = Field(
        foreign_key="source.id", ondelete="CASCADE", primary_key=True, index=True
    )


class SourcePart(SQLModel, table=True):
    """One page of a source. References use character positions in the text."""

    __tablename__ = "source_part"
    __table_args__ = (UniqueConstraint("source_id", "page_number"),)

    id: int | None = primary_key()
    source_id: int = Field(foreign_key="source.id", ondelete="CASCADE")
    page_number: int
    text: str
    image_path: str
    text_boxes: list[TextBox] = Field(sa_type=ValidatedJSON(list[TextBox]))
    embedding: list[float] | None = embedding()


class SourceImage(SQLModel, table=True):
    __tablename__ = "source_image"

    id: int | None = primary_key()
    source_part_id: int = Field(
        foreign_key="source_part.id", ondelete="CASCADE", index=True
    )
    image_path: str
    box: Box = Field(sa_type=ValidatedJSON(Box))
    caption: str | None = None


class SourceReference(SQLModel, table=True):
    """The evidence for one item: a text range of a source part, or a source image."""

    __tablename__ = "source_reference"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(concept_id, lesson_page_id, exercise_id) = 1",
            name="one_owner",
        ),
        CheckConstraint(
            "num_nonnulls(source_part_id, source_image_id) = 1", name="one_target"
        ),
        CheckConstraint(
            "num_nonnulls(source_part_id, start, length) IN (0, 3)", name="text_range"
        ),
        CheckConstraint("start >= 0 AND length > 0", name="valid_range"),
    )

    id: int | None = primary_key()
    concept_id: int | None = Field(
        default=None, foreign_key="concept.id", ondelete="CASCADE", index=True
    )
    lesson_page_id: int | None = Field(
        default=None, foreign_key="lesson_page.id", ondelete="CASCADE", index=True
    )
    exercise_id: int | None = Field(
        default=None, foreign_key="exercise.id", ondelete="CASCADE", index=True
    )
    source_part_id: int | None = Field(
        default=None, foreign_key="source_part.id", ondelete="RESTRICT", index=True
    )
    start: int | None = None
    length: int | None = None
    source_image_id: int | None = Field(
        default=None, foreign_key="source_image.id", ondelete="RESTRICT", index=True
    )
