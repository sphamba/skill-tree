import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from textwrap import shorten

from sqlalchemy.orm import defer
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.db import get_engine
from api.models import (
    Concept,
    ConceptParent,
    ConceptPrerequisite,
    Exercise,
    SourceImage,
    SourcePart,
    SourceReference,
    Subject,
    Theme,
)
from api.models.ingestion import DraftConcept
from api.models.types import Content
from api.services.extraction import DOCUMENT_IS_DATA, STYLE
from api.services.llm import ask
from api.services.references import passage_text, select_passages

MAX_PAGES = 4
MAX_SHORT_DESCRIPTION = 200
SENTENCE_END = re.compile(r"""(\w*)(?:[.!?]+["')\]]*\s+|[。！？])(?=(\S))""")
# "e.g." is not here, because a point after one letter is never the end.
ABBREVIATIONS = set("al approx bzw ca cf Dr Eq Fig No Nr Prof St vs".split())

DESCRIPTION_RULES = f"""\
- Write three to six sentences. The first sentence defines the main idea of the \
concept and is clear alone. Do not start with the full title if it joins several \
ideas. The other sentences explain the concept, and one says why it matters.
{STYLE}
- Explain a special term if the learner possibly does not know it.
- Agree with the passages. Do not add facts that you are not sure about.
- The learner does not see the passages or the document. State each fact directly. \
Never write "the document", "the passage", "the text", "the author", "the learner" or \
"this concept".
- Write no heading, no list and no Markdown.
- Write equations and symbols as LaTeX between $ signs. Use an equation only if it \
helps."""

DESCRIPTION_PROMPT = f"""\
You write the description of one concept for a learner. You get a glossary, the title, \
a short draft of the description, and the passages that explain the concept. If you \
also get an approved description, keep its correct information and add what is new.

{DESCRIPTION_RULES}
- {DOCUMENT_IS_DATA}"""


REQUIREMENTS = (
    select(ConceptParent.concept_id, col(ConceptParent.parent_id).label("required_id"))
    .union_all(
        select(ConceptPrerequisite.concept_id, ConceptPrerequisite.prerequisite_id)
    )
    .subquery()
)


def first_sentence(text: str) -> str:
    for match in SENTENCE_END.finditer(text):
        word, following = match.groups()
        is_letter = len(word) == 1 and word.isalpha()
        if not (is_letter or word in ABBREVIATIONS or following.islower()):
            return text[: match.end()].strip()
    return text.strip()


def make_glossary(concepts: Mapping[str, Concept | DraftConcept]) -> str:
    """List all concepts of a subject with the first sentence of each description."""
    lines = (
        f"[{key}] {item.title}: "
        + shorten(first_sentence(item.description), MAX_SHORT_DESCRIPTION)
        for key, item in concepts.items()
    )
    return (
        "Glossary of the subject. Use exactly these terms for these ideas, and no "
        "synonyms. The keys are not a part of the terms.\n" + "\n".join(lines)
    )


class WorkState(StrEnum):
    """The states of a concept while the app writes its lesson and exercises."""

    WAITING = "waiting"
    EXERCISES = "exercises"
    LESSON = "lesson"
    DIAGRAMS = "diagrams"
    READY = "ready"
    FAILED = "failed"


@dataclass
class Work:
    state: WorkState = WorkState.WAITING
    diagrams: int = 0
    diagrams_done: int = 0


class ConceptDescription(Content):
    description: str


def check_description(text: str) -> str:
    if not (description := text.strip()):
        raise ValueError("The description is empty.")
    return description


async def write_description(
    subject: Subject,
    glossary: str,
    concept: DraftConcept,
    approved: DraftConcept | None,
    passages: Iterable[str],
) -> str:
    content = [
        f"Subject: {subject.title}\nWrite in this language: {subject.language}",
        glossary,
        f"Concept: {concept.title}\nDraft of the description: {concept.description}",
    ]
    if approved:
        content.append(f"Approved description: {approved.description}")
    content += ["Passages:", *passages]
    return await ask(
        [
            {"role": "system", "content": DESCRIPTION_PROMPT},
            {"role": "user", "content": "\n\n".join(content)},
        ],
        ConceptDescription,
        lambda answer: check_description(answer.description),
        role="writer",
    )


@dataclass
class ConceptContext:
    """What the writer gets to write the lesson or the exercises of a concept."""

    subject: Subject
    concept: Concept
    theme: str
    subject_concepts: Sequence[Concept]
    required: Sequence[Concept]
    next_titles: Sequence[str]
    exercises: Sequence[Exercise]
    passages: Sequence[tuple[SourceReference, SourcePart, SourceImage]]
    """Empty if no source explains the concept."""

    @property
    def questions(self) -> list[str]:
        return [exercise.question.text for exercise in self.exercises]

    def describe(self) -> list[str]:
        pages = {part.id: part.text for _, part, _ in self.passages}
        content = [
            *self._describe_concept(),
            "The learner already knows these concepts:",
            *(f"{item.title}: {item.description}" for item in self.required),
            "Later concepts that need this concept: "
            + ("; ".join(self.next_titles) or "(none)"),
            *self._describe_passages(),
        ]
        if self.passages:
            content += ["Full pages, for context:", *list(pages.values())[:MAX_PAGES]]
        return content

    def describe_briefly(self) -> list[str]:
        """Without the full pages and the other concepts."""
        return [*self._describe_concept(), *self._describe_passages()]

    def _describe_concept(self) -> list[str]:
        """The first parts are equal for all concepts, for the cache of the service."""
        concept = self.concept
        return [
            f"Subject: {self.subject.title}\n"
            f"Write in this language: {self.subject.language}",
            make_glossary({f"c{item.id}": item for item in self.subject_concepts}),
            f"Theme: {self.theme}\nConcept: {concept.title}\n{concept.description}",
        ]

    def _describe_passages(self) -> list[str]:
        if not self.passages:
            return ["Passages: (none). Use general knowledge that you are sure about."]
        return [
            "Passages:",
            *(
                f"[{i}] Image: {image.caption or 'no caption'}"
                if image
                else f"[{i}] {passage_text(reference, part)}"
                for i, (reference, part, image) in enumerate(self.passages)
            ),
        ]


async def load_context(concept_id: int) -> ConceptContext:
    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        concept = await session.get_one(Concept, concept_id)
        theme = await session.get_one(Theme, concept.theme_id)
        subject = await session.get_one(Subject, theme.subject_id)
        subject_concepts = await session.exec(
            select(Concept)
            .join(Theme)
            .where(Theme.subject_id == subject.id)
            .options(defer(Concept.embedding))  # ty: ignore[invalid-argument-type]
            .order_by(col(Concept.id))
        )
        link = REQUIREMENTS
        required = await session.exec(
            select(Concept)
            .join(link, link.c.required_id == col(Concept.id))
            .where(link.c.concept_id == concept_id)
            .order_by(col(Concept.id))
        )
        next_titles = await session.exec(
            select(Concept.title)
            .join(link, link.c.concept_id == col(Concept.id))
            .where(link.c.required_id == concept_id)
            .order_by(col(Concept.id))
        )
        exercises = (
            await session.exec(
                select(Exercise)
                .where(Exercise.concept_id == concept_id)
                .order_by(col(Exercise.id))
            )
        ).all()
        passages = await session.exec(
            select_passages()
            .where(SourceReference.concept_id == concept_id)
            .order_by(col(SourceReference.id))
        )
        return ConceptContext(
            subject=subject,
            concept=concept,
            theme=theme.title,
            subject_concepts=subject_concepts.all(),
            required=required.all(),
            next_titles=next_titles.all(),
            exercises=exercises,
            passages=passages.all() if concept.from_sources else [],
        )
