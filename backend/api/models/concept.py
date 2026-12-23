from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    UniqueConstraint,
    false,
    true,
)
from sqlmodel import Field, SQLModel

from api.models.types import Content, ValidatedJSON, embedding, primary_key


class Subject(SQLModel, table=True):
    id: int | None = primary_key()
    title: str
    description: str = ""
    language: str = Field(
        default="English", sa_column_kwargs={"server_default": "English"}
    )
    icon_path: str | None = None


class Theme(SQLModel, table=True):
    # The links between concepts need this unique key for their foreign keys.
    __table_args__ = (UniqueConstraint("id", "subject_id"),)

    id: int | None = primary_key()
    subject_id: int = Field(foreign_key="subject.id", ondelete="CASCADE", index=True)
    title: str
    position: int = 0
    icon_path: str | None = None


class ContentRequest(Content):
    """The content of a concept that the writer must still write."""

    lesson: bool = True
    """False if only exercises are missing."""
    instruction: str = ""
    report: str = ""
    """What is wrong in the present lesson. The writer corrects only this."""
    page_id: int | None = None
    """The lesson page that the report is about."""


class Concept(SQLModel, table=True):
    # The links between concepts need this unique key for their foreign keys.
    __table_args__ = (UniqueConstraint("id", "theme_id"),)

    id: int | None = primary_key()
    theme_id: int = Field(foreign_key="theme.id", ondelete="CASCADE", index=True)
    title: str
    description: str
    from_sources: bool = Field(
        default=True,
        sa_column_kwargs={"server_default": true()},
        description="False if the sources mention the concept but do not explain it.",
    )
    icon_path: str | None = None
    embedding: list[float] | None = embedding()
    content_request: ContentRequest | None = Field(
        default=None, sa_type=ValidatedJSON(ContentRequest)
    )
    content_error: str | None = None
    """The reason why the request stopped. It continues when this is empty."""
    new_information: bool = Field(
        default=False,
        sa_column_kwargs={"server_default": false()},
        description="The concept changed after the lesson was written: a document "
        "added passages, or a correction changed the title or the description.",
    )
    report: str | None = None
    """What the learner reported about the concept. It stays until the writer examined
    it."""
    report_error: str | None = None
    """The reason why the correction stopped. It continues when this is empty."""


class ConceptParent(SQLModel, table=True):
    """The theme_id column is in both foreign keys, so both concepts have one theme."""

    __tablename__ = "concept_parent"
    __table_args__ = (
        ForeignKeyConstraint(
            ["concept_id", "theme_id"],
            ["concept.id", "concept.theme_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["parent_id", "theme_id"],
            ["concept.id", "concept.theme_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("concept_id <> parent_id", name="not_itself"),
    )

    concept_id: int = Field(primary_key=True)
    parent_id: int = Field(primary_key=True, index=True)
    theme_id: int


class ConceptPrerequisite(SQLModel, table=True):
    """The foreign keys keep both themes in one subject, and the check keeps them
    different."""

    __tablename__ = "concept_prerequisite"
    __table_args__ = (
        ForeignKeyConstraint(
            ["concept_id", "theme_id"],
            ["concept.id", "concept.theme_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["prerequisite_id", "prerequisite_theme_id"],
            ["concept.id", "concept.theme_id"],
            name="fk_concept_prerequisite_prerequisite_id_concept",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["theme_id", "subject_id"],
            ["theme.id", "theme.subject_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["prerequisite_theme_id", "subject_id"],
            ["theme.id", "theme.subject_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("theme_id <> prerequisite_theme_id", name="different_themes"),
    )

    concept_id: int = Field(primary_key=True)
    prerequisite_id: int = Field(primary_key=True, index=True)
    theme_id: int
    prerequisite_theme_id: int
    subject_id: int
