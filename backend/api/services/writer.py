from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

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
from api.models.exercise import FixedExercise, PromptExercise
from api.models.ingestion import DraftConcept
from api.models.types import Content
from api.services.extraction import DOCUMENT_IS_DATA
from api.services.llm import ask
from api.services.references import passage_text, select_passages

MAX_PAGES = 4

DESCRIPTION_PROMPT = f"""\
You write the description of one concept for a learner. You get the title, a short \
draft of the description, and the passages that explain the concept. If you also get \
an approved description, keep its correct information and add what is new.

- Write two to four sentences. Say what the concept is, and why it matters.
- Use simple and exact words. Explain a special term if the learner possibly does not \
know it.
- Agree with the passages. Do not add facts that you are not sure about.
- The learner does not see the passages or the document. State each fact directly. \
Never write "the document", "the passage", "the text", "the author" or "this concept".
- Do not start with the title as a heading. Write no list and no Markdown.
- Write equations and symbols as LaTeX between $ signs. Use an equation only if it \
helps.
{DOCUMENT_IS_DATA}"""


REQUIREMENTS = (
    select(ConceptParent.concept_id, col(ConceptParent.parent_id).label("required_id"))
    .union_all(
        select(ConceptPrerequisite.concept_id, ConceptPrerequisite.prerequisite_id)
    )
    .subquery()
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


async def write_description(
    subject: Subject,
    concept: DraftConcept,
    approved: DraftConcept | None,
    passages: Iterable[str],
) -> str:
    def accept(answer: ConceptDescription) -> str:
        if not (description := answer.description.strip()):
            raise ValueError("The description is empty.")
        return description

    content = [
        f"Subject: {subject.title}\nWrite in this language: {subject.language}",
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
        accept,
        role="writer",
    )


@dataclass
class ConceptContext:
    """What the writer gets to write the lesson or the exercises of a concept."""

    subject: Subject
    concept: Concept
    theme: str
    required: Sequence[Concept]
    next_titles: Sequence[str]
    questions: list[str]
    exercises: int
    passages: Sequence[tuple[SourceReference, SourcePart, SourceImage]]
    """Empty if no source explains the concept."""

    def describe(self) -> list[str]:
        concept = self.concept
        pages = {part.id: part.text for _, part, _ in self.passages}
        content = [
            f"Write in this language: {self.subject.language}",
            f"Subject: {self.subject.title}\nTheme: {self.theme}",
            f"Concept: {concept.title}\n{concept.description}",
            "The learner already knows these concepts:",
            *(f"{item.title}: {item.description}" for item in self.required),
            "Later concepts that need this concept: "
            + ("; ".join(self.next_titles) or "(none)"),
        ]
        if not self.passages:
            return [
                *content,
                "Passages: (none). Use general knowledge that you are sure about.",
            ]
        return [
            *content,
            "Passages:",
            *(
                f"[{i}] Image: {image.caption or 'no caption'}"
                if image
                else f"[{i}] {passage_text(reference, part)}"
                for i, (reference, part, image) in enumerate(self.passages)
            ),
            "Full pages, for context:",
            *list(pages.values())[:MAX_PAGES],
        ]


async def load_context(concept_id: int) -> ConceptContext:
    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        concept = await session.get_one(Concept, concept_id)
        theme = await session.get_one(Theme, concept.theme_id)
        subject = await session.get_one(Subject, theme.subject_id)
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
            required=required.all(),
            next_titles=next_titles.all(),
            questions=[
                item.content.question.text
                for item in exercises
                if isinstance(item.content, FixedExercise | PromptExercise)
            ],
            exercises=len(exercises),
            passages=passages.all() if concept.from_sources else [],
        )
