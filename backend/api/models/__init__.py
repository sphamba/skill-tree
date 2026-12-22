"""Import each table model here. Alembic reads the tables from SQLModel.metadata."""

from api.models.completion import Answer, Completion
from api.models.concept import (
    Concept,
    ConceptParent,
    ConceptPrerequisite,
    Subject,
    Theme,
)
from api.models.exercise import Exercise
from api.models.ingestion import Ingestion, IngestionPage
from api.models.lesson import Lesson, LessonPage
from api.models.source import (
    Source,
    SourceImage,
    SourcePart,
    SourceReference,
    SubjectSource,
)

__all__ = [
    "Answer",
    "Completion",
    "Concept",
    "ConceptParent",
    "ConceptPrerequisite",
    "Exercise",
    "Ingestion",
    "IngestionPage",
    "Lesson",
    "LessonPage",
    "Source",
    "SourceImage",
    "SourcePart",
    "SourceReference",
    "Subject",
    "SubjectSource",
    "Theme",
]
