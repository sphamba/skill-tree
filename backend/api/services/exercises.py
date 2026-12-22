import random
from collections.abc import Sequence

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.db import get_engine
from api.models import (
    Concept,
    Exercise,
    SourceImage,
    SourcePart,
    SourceReference,
)
from api.models.exercise import FixedExercise, MultipleChoiceQuestion
from api.models.types import Content
from api.services.extraction import (
    DOCUMENT_IS_DATA,
    QUESTION_RULES,
    AnswerQuestion,
)
from api.services.llm import InvalidAnswerError, ask
from api.services.references import copy_reference
from api.services.writer import call_limit, load_context

EXERCISES_PER_CONCEPT = 5

PROMPT = f"""\
You write exercises for one concept. The learner reads a lesson about it first.

- Write exactly the number of exercises that the user asks for.
- Mix multiple-choice and open questions, and increase the difficulty.
- Train understanding and use of the concept, not facts about the document.
- Do not repeat an existing question.
- Use only information that the passages support, or that follows from them.
- `passages` lists the numbers of the passages that support the answer. Give one or \
more. If there are no passages, use knowledge that you are sure about, and give an \
empty list.
- The app changes the order of the choices. Do not mention the letter or position of \
a choice, and do not write a choice such as "all of the above".
{QUESTION_RULES}
Write equations as LaTeX between $ signs.
{DOCUMENT_IS_DATA}"""


class NewExercise(AnswerQuestion):
    passages: list[int]


class ExerciseAnswer(Content):
    exercises: list[NewExercise]


async def add_exercises(concept_id: int) -> None:
    """Write exercises until the concept has five."""
    context = await load_context(concept_id)
    passages = context.passages
    missing = EXERCISES_PER_CONCEPT - context.exercises
    if missing <= 0:
        return
    content = "\n\n".join(
        [
            f"Number of exercises: {missing}",
            "Existing questions:\n" + ("\n".join(context.questions) or "(none)"),
            *context.describe(),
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
        async with call_limit():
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
    await _save(concept_id, best, passages)
    if failure and len(best) < missing:
        raise failure


def _convert(
    item: NewExercise, concept_id: int, passages: int
) -> tuple[Exercise, list[int]]:
    numbers = sorted(set(item.passages))
    if bool(numbers) != bool(passages) or not all(
        0 <= number < passages for number in numbers
    ):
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
    concept_id: int,
    exercises: list[tuple[Exercise, list[int]]],
    passages: Sequence[tuple[SourceReference, SourcePart, SourceImage]],
) -> None:
    async with AsyncSession(get_engine()) as session:
        # A second process must not add more exercises at the same time.
        await session.exec(
            select(Concept.id).where(Concept.id == concept_id).with_for_update()
        )
        existing = await session.exec(
            select(func.count(col(Exercise.id))).where(
                Exercise.concept_id == concept_id
            )
        )
        missing = max(0, EXERCISES_PER_CONCEPT - existing.one())
        for exercise, numbers in exercises[:missing]:
            session.add(exercise)
            await session.flush()
            session.add_all(
                copy_reference(passages[number][0], exercise_id=exercise.id)
                for number in numbers
            )
        await session.commit()
