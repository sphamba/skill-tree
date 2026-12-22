import asyncio
import logging

from openai import BadRequestError, UnprocessableEntityError
from sqlalchemy.orm import defer
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.db import get_engine
from api.models import (
    Concept,
    Exercise,
    SourceImage,
    SourcePart,
    SourceReference,
    Subject,
    Theme,
)
from api.models.exercise import (
    FixedExercise,
    MultipleChoiceQuestion,
    PromptExercise,
    Question,
)
from api.models.types import Content
from api.services.extraction import (
    DOCUMENT_IS_DATA,
    QUESTION_RULES,
    AnswerQuestion,
)
from api.services.llm import InvalidAnswerError, ask

logger = logging.getLogger(__name__)

EXERCISES_PER_CONCEPT = 5
MAX_PAGES = 4

PROMPT = f"""\
You write exercises for one concept, from the passages that explain it.

- Write exactly the number of exercises that the user asks for.
- Mix multiple-choice and open questions, and increase the difficulty.
- Train understanding and use of the concept, not facts about the document.
- Do not repeat an existing question.
- Use only information that the passages support, or that follows from them.
- `passages` lists the numbers of the passages that support the answer. Give one or \
more.
{QUESTION_RULES}
Write equations as LaTeX between $ signs.
{DOCUMENT_IS_DATA}"""


class NewExercise(AnswerQuestion):
    passages: list[int]


class ExerciseAnswer(Content):
    exercises: list[NewExercise]


async def add_missing_exercises(subject_id: int) -> list[str]:
    """Return the titles of the concepts that did not get their exercises."""
    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        subject = await session.get_one(Subject, subject_id)
        concepts = (
            await session.exec(
                select(Concept.id, Concept.title)
                .join(Theme)
                .outerjoin(Exercise)
                .where(Theme.subject_id == subject_id, col(Concept.from_sources))
                .group_by(col(Concept.id))
                .having(func.count(col(Exercise.id)) < EXERCISES_PER_CONCEPT)
                .order_by(col(Concept.id))
            )
        ).all()
    limit = asyncio.Semaphore(get_settings().ingestion_parallel_calls)

    async def add(concept_id: int, title: str) -> str | None:
        async with limit:
            try:
                await _add_exercises(subject, concept_id)
            except (
                InvalidAnswerError,
                BadRequestError,
                UnprocessableEntityError,
            ) as error:
                logger.warning("No exercises for %s: %s", title, error)
                return title
        logger.info("Exercises added: %s", title)
        return None

    try:
        async with asyncio.TaskGroup() as group:
            tasks = [
                group.create_task(add(concept_id, title))
                for concept_id, title in concepts
                if concept_id
            ]
    except ExceptionGroup as errors:
        raise errors.exceptions[0] from errors
    return [title for task in tasks if (title := task.result())]


async def _add_exercises(subject: Subject, concept_id: int) -> None:
    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        concept = await session.get_one(Concept, concept_id)
        existing = (
            await session.exec(
                select(Exercise).where(Exercise.concept_id == concept_id)
            )
        ).all()
        passages = (
            await session.exec(
                select(SourceReference, SourcePart, SourceImage)
                .outerjoin(
                    SourceImage,
                    col(SourceReference.source_image_id) == col(SourceImage.id),
                )
                .join(
                    SourcePart,
                    col(SourcePart.id)
                    == func.coalesce(
                        SourceReference.source_part_id, SourceImage.source_part_id
                    ),
                )
                .options(defer(SourcePart.embedding))  # ty: ignore[invalid-argument-type]
                .where(SourceReference.concept_id == concept_id)
                .order_by(col(SourceReference.id))
            )
        ).all()
    if not passages:
        raise InvalidAnswerError("The concept has no references.")
    missing = EXERCISES_PER_CONCEPT - len(existing)

    def passage_text(
        reference: SourceReference, part: SourcePart, image: SourceImage | None
    ) -> str:
        if image:
            return f"Image: {image.caption or 'no caption'}"
        start = reference.start or 0
        return part.text[start : start + (reference.length or 0)]

    pages = {part.id: part.text for _, part, _ in passages}
    questions = [
        item.content.question.text
        for item in existing
        if isinstance(item.content, FixedExercise | PromptExercise)
    ]
    content = "\n\n".join(
        [
            f"Write in this language: {subject.language}",
            f"Concept: {concept.title}\n{concept.description}",
            f"Number of exercises: {missing}",
            "Existing questions:\n" + ("\n".join(questions) or "(none)"),
            "Passages:",
            *(f"[{i}] {passage_text(*passage)}" for i, passage in enumerate(passages)),
            "Full pages, for context:",
            *list(pages.values())[:MAX_PAGES],
        ]
    )

    def accept(answer: ExerciseAnswer) -> list[tuple[Exercise, list[int]]]:
        if len(answer.exercises) != missing:
            raise ValueError(f"Write exactly {missing} exercises.")
        result = []
        questions: list[Question] = []
        for item in answer.exercises:
            numbers = sorted(set(item.passages))
            if not numbers or not all(0 <= n < len(passages) for n in numbers):
                raise ValueError(f'"{item.question}" cites a missing passage.')
            if not 1 <= item.difficulty <= 5:
                raise ValueError("The difficulty must be from 1 to 5.")
            question = item.convert()
            questions.append(question)
            exercise = Exercise(
                concept_id=concept_id,
                difficulty=item.difficulty,
                content=FixedExercise(question=question),
            )
            result.append((exercise, numbers))
        choices = sum(isinstance(q, MultipleChoiceQuestion) for q in questions)
        if missing > 1 and choices in (0, missing):
            raise ValueError("Mix multiple-choice and open questions.")
        return result

    exercises = await ask(
        [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": content},
        ],
        ExerciseAnswer,
        accept,
    )
    async with AsyncSession(get_engine()) as session:
        for exercise, numbers in exercises:
            session.add(exercise)
            await session.flush()
            for number in numbers:
                reference = passages[number][0]
                session.add(
                    SourceReference(
                        exercise_id=exercise.id,
                        **reference.model_dump(
                            include={
                                "source_part_id",
                                "start",
                                "length",
                                "source_image_id",
                            }
                        ),
                    )
                )
        await session.commit()
