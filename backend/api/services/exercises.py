import asyncio
import logging
import random
from collections.abc import Sequence

from openai import BadRequestError, UnprocessableEntityError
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
)
from api.models.types import Content
from api.services.extraction import (
    DOCUMENT_IS_DATA,
    QUESTION_RULES,
    AnswerQuestion,
)
from api.services.llm import InvalidAnswerError, ask
from api.services.references import passage_text, select_passages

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
- The app changes the order of the choices. Do not mention the letter or position of \
a choice, and do not write a choice such as "all of the above".
{QUESTION_RULES}
Write equations as LaTeX between $ signs.
{DOCUMENT_IS_DATA}"""


class NewExercise(AnswerQuestion):
    passages: list[int]


class ExerciseAnswer(Content):
    exercises: list[NewExercise]


async def add_missing_exercises(subject_id: int) -> list[str]:
    """Return the titles of the concepts that did not get all their exercises."""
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
                logger.warning("Missing exercises for %s: %s", title, error)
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
                select_passages()
                .where(SourceReference.concept_id == concept_id)
                .order_by(col(SourceReference.id))
            )
        ).all()
    if not passages:
        raise InvalidAnswerError("The concept has no references.")
    missing = EXERCISES_PER_CONCEPT - len(existing)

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
            *(
                f"[{i}] Image: {image.caption or 'no caption'}"
                if image
                else f"[{i}] {passage_text(reference, part)}"
                for i, (reference, part, image) in enumerate(passages)
            ),
            "Full pages, for context:",
            *list(pages.values())[:MAX_PAGES],
        ]
    )

    best: list[tuple[Exercise, list[int]]] = []

    def accept(answer: ExerciseAnswer) -> None:
        nonlocal best
        valid = []
        problems = []
        for number, item in enumerate(answer.exercises, 1):
            try:
                valid.append(_convert(item, concept_id, len(passages)))
            except ValueError as error:
                problems.append(f"Exercise {number}: {error}")
        if len(valid) >= len(best):
            best = valid[:missing]
        if len(answer.exercises) != missing:
            problems.append(f"Write exactly {missing} exercises.")
        choices = sum(bool(item.choices) for item in answer.exercises)
        if missing > 1 and choices in (0, len(answer.exercises)):
            problems.append("Mix multiple-choice and open questions.")
        if problems:
            raise ValueError("\n".join(problems))

    failure = None
    try:
        await ask(
            [
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": content},
            ],
            ExerciseAnswer,
            accept,
            role="writer",
        )
    except InvalidAnswerError as error:
        failure = error
    await _save(best, passages)
    if failure and len(best) < missing:
        raise failure


def _convert(
    item: NewExercise, concept_id: int, passages: int
) -> tuple[Exercise, list[int]]:
    numbers = sorted(set(item.passages))
    if not numbers or not all(0 <= number < passages for number in numbers):
        raise ValueError(f'"{item.question}" cites a missing passage.')
    if not 1 <= item.difficulty <= 5:
        raise ValueError("The difficulty must be from 1 to 5.")
    question = item.convert()
    if isinstance(question, MultipleChoiceQuestion):
        choices = random.sample(question.choices, len(question.choices))  # noqa: S311
        question = question.model_copy(update={"choices": tuple(choices)})
    exercise = Exercise(
        concept_id=concept_id,
        difficulty=item.difficulty,
        content=FixedExercise(question=question),
    )
    return exercise, numbers


async def _save(
    exercises: list[tuple[Exercise, list[int]]],
    passages: Sequence[tuple[SourceReference, SourcePart, SourceImage]],
) -> None:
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
