from typing import Annotated, Literal

from pydantic import Field as ContentField
from sqlalchemy import Computed, UniqueConstraint
from sqlmodel import Field, SQLModel

from api.models.types import Content, Text, ValidatedJSON, primary_key


class IllustrationContent(Content):
    alt: Text


class ImageIllustration(IllustrationContent):
    """A picture of a source page. The page also has a reference to it."""

    type: Literal["image"] = "image"
    source_id: int
    source_image_id: int


class DiagramIllustration(IllustrationContent):
    type: Literal["diagram"] = "diagram"
    source: Text


class EquationIllustration(IllustrationContent):
    type: Literal["equation"] = "equation"
    latex: Text


class VideoIllustration(IllustrationContent):
    type: Literal["video"] = "video"
    url: Text


Illustration = Annotated[
    ImageIllustration | DiagramIllustration | EquationIllustration | VideoIllustration,
    ContentField(discriminator="type"),
]


class Lesson(SQLModel, table=True):
    id: int | None = primary_key()
    concept_id: int = Field(foreign_key="concept.id", ondelete="CASCADE", unique=True)


class LessonPage(SQLModel, table=True):
    """The text is Markdown. A link to a concept has the form [words](concept:42)."""

    __tablename__ = "lesson_page"
    __table_args__ = (UniqueConstraint("lesson_id", "position", deferrable=True),)
    __mapper_args__ = {"eager_defaults": True}

    id: int | None = primary_key()
    lesson_id: int = Field(foreign_key="lesson.id", ondelete="CASCADE")
    position: int
    text: str
    illustration: Illustration = Field(sa_type=ValidatedJSON(Illustration))
    illustration_type: str | None = Field(
        default=None,
        nullable=False,
        sa_column_args=[Computed("illustration ->> 'type'", persisted=True)],
    )
