"""Makes the variants of the exercises, with a script or with an LLM."""

import json
import logging
import random
import re

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.db import get_engine
from api.models import Completion, Exercise
from api.models.exercise import (
    AnswerForm,
    CalculationQuestion,
    MultipleChoiceQuestion,
    Question,
)
from api.models.types import Content
from api.services.answer_check import check_solution
from api.services.answer_parser import check_symbols, parse_answer, to_latex
from api.services.extraction import (
    DOCUMENT_IS_DATA,
    LEARNER_RULES,
    QUESTION_RULES,
    AnswerChoice,
    QuestionAnswer,
)
from api.services.llm import ask, check_texts
from api.services.sandbox import ScriptError, can_run_scripts, run_script
from api.services.writer import ConceptContext, load_context

logger = logging.getLogger(__name__)

SCRIPT_TESTS = 10
MAX_TEST_TIME = 10  # seconds
"""A script that is slower in a test is refused, because each variant runs it."""
MIN_DIFFERENT = 7
"""The number of different questions that the tests of a script must give."""
MAX_SEEDS = 5
MIN_DIGITS = 5
"""The significant digits of a solution that the script does not round."""
MAX_QUESTION_LENGTH = 10_000

TEXT_RULES = f"""\
Write equations as LaTeX between $ signs.
{DOCUMENT_IS_DATA}"""
RULES = f"""\
- The app changes the order of the choices. Do not mention the letter or position of \
a choice, and do not write a choice such as "all of the above".
{QUESTION_RULES}
{TEXT_RULES}"""

VARIANT_PROMPT = f"""\
You write a new variant of one exercise. The learner knows the solution of the first \
and the present variant, and must not be able to answer the new one from memory.

- Test exactly the skill of the first variant, with the same difficulty. Do not go to \
a different part of the concept.
- The solution must be different. Other words for the same question are not a new \
variant. Change the values, or ask for the opposite. For a question about meaning or \
reasons, invent a specific case with its own data or observations, and ask the learner \
to apply the idea to it. For a choice of statements, write new statements, with a \
different number of correct ones if possible.
- Use only information that the passages support, or that follows from them. If you \
change an object or a quantity, examine if the passages support the statement for the \
new one also.
- First write the question in `question`. Then solve it step by step in `solution`, \
and examine your result. Then write the choices or the answer, so that they agree with \
your solution. The learner does not see `solution`.
- Wrong choices come from typical errors of learners. Each one must be clearly wrong, \
and its explanation says which error leads to it.
{RULES}"""

SCRIPT_RULES = f"""\
You write a Python script that makes variants of one exercise. Each run prints one \
variant with different values.

- The script prints one JSON object with `json.dumps`, and nothing else.
- Each variant tests the same skill as the exercise, with the same difficulty and \
language.
- The app starts `random` with a new seed for each run. Take all values from `random`. \
There must be 50 or more different questions.
- Calculate the solution and all numbers in the explanations from the values. Do not \
copy a result from the exercise. Use exact numbers (`fractions` or `sympy`), or round \
to a reasonable number of digits and say this in the question.
- Do not use trivial cases, for example values that are all zero. Select values that \
give a realistic question, and numbers that a learner can calculate by hand if the \
exercise permits this.
- A run needs less than {MAX_TEST_TIME} seconds.
- Only the standard library, sympy and numpy are available. There are no files and no \
network.
- Write LaTeX in raw strings, for example r"$\\frac{{a}}{{b}}$", and insert the values \
with `replace` or `%`. The braces of LaTeX are a problem in f-strings.
- Write numbers and signs as a person does: $x - 3$, not $x + -3$, and $x$, not $1x$. \
Put a negative number in parentheses before a power or after a sign: $(-2)^2$."""  # noqa: S608

SCRIPT_PROMPT = f"""\
{SCRIPT_RULES}
- The JSON object is {{"question": str, "choices": [{{"text": str, "correct": bool, \
"explanation": str}}], "answer": str}}. Keep the answer type of the exercise and its \
number of choices.
- Calculate each wrong choice from a typical error of learners. Its explanation says \
which error leads to it.
- For some values, two choices can become equal, or a wrong choice can become correct. \
Examine this in the script, and take new values until all choices are different and \
only the correct ones are correct.
{RULES}"""  # noqa: S608

CALCULATION_PROMPT = f"""\
{SCRIPT_RULES}
- The learner types the answer as one number or one formula, and the app compares it \
with your solution. The JSON object is {{"question": str, "solution": str, \
"tolerance": float, "unit": str, "symbols": [str], "form": str, "explanation": str}}.
- The question asks for exactly one number or formula, not for a list, an equation, a \
matrix or a text. Change the question of the exercise if this is necessary.
- `solution` is the result in the notation of the learner: `3/4`, `-2.5`, `1.5e-3`, \
`2*x^2`, `sqrt(2)`, `pi`, `e^(-x)`, `ln(x)`, `log_10(x)`, `sin(x)`, `abs(x)`, and `i` \
for the imaginary unit. It has no LaTeX and no unit. `str()` of a sympy expression is \
correct, but replace `log(` by `ln(`, `I` by `i`, and `E` by `e`.
- `tolerance` is the accepted error as a part of the solution. It is 0 if the solution \
is an integer, an exact fraction or a formula. If the learner must round, it is 0.01.
- If the learner must round, the question says "Round to 3 significant digits". Never \
use decimal places, because they remove the digits of a small number. `solution` is \
not 0, and it is not rounded as the learner does: it has 6 significant digits, for \
example `f"{{x:.6g}}"`.
- If the solution is an exact fraction or a root, the question asks for the exact \
value. Use this only if the numerator and the denominator are less than 1000. In \
other cases, the learner must round.
- `unit` is the unit of the solution as Markdown, for example "m" or \
"$\\mathrm{{m/s^2}}$", or an empty string. The app shows it after the field, and the \
learner does not type it. If the quantity has a unit, the question says in which unit \
the answer must be.
- `symbols` lists the variables that a formula can contain, for example ["x", "v_0", \
"omega"]. Give all variables of the question that a learner could use, and only these. \
The question explains each one and writes it as LaTeX, for example $v_0$. For a \
number, the list is empty.
- `form` is "expanded", "factored" or "simplified" if this form is the task, and the \
question then says it. Use "simplified" also if an exact number is the task, because \
"any" also accepts a calculation without its result, for example 17*23. In all other \
cases, it is "any".
- `explanation` shows the steps from the values to the solution in 1 to 4 short \
sentences. It ends with the solution, rounded as the question says.
{LEARNER_RULES}
{TEXT_RULES}"""  # noqa: S608


class VariantChangedError(ValueError):
    def __init__(self) -> None:
        super().__init__(
            "The app did not use this answer or report, because the exercise changed "
            "or has a newer answer. The page shows the present question."
        )


class VariantAnswer(Content):
    question: str
    solution: str
    choices: list[AnswerChoice]
    answer: str


class ScriptAnswer(Content):
    script: str


class CalculationAnswer(Content):
    """What the script for a number or a formula prints."""

    question: str
    solution: str
    tolerance: float
    unit: str
    symbols: list[str]
    form: AnswerForm
    explanation: str

    def convert(self) -> CalculationQuestion:
        check_symbols(self.symbols)
        try:
            latex = to_latex(parse_answer(self.solution, self.symbols))
        except ValueError as error:
            raise ValueError(f"The solution {self.solution!r}: {error}") from None
        if self.symbols and self.tolerance:
            raise ValueError("The tolerance of a formula must be 0.")
        return CalculationQuestion(
            text=self.question,
            solution=self.solution,
            solution_latex=latex,
            tolerance=self.tolerance,
            unit=self.unit.strip(),
            symbols=tuple(self.symbols),
            form=self.form,
            explanation=self.explanation,
        )


def seen_variant(exercise: Exercise, number: int) -> Question:
    if number == exercise.variant_number:
        return exercise.present_variant
    if number == exercise.variant_number - 1 and exercise.previous_variant:
        return exercise.previous_variant
    raise VariantChangedError


async def lock_try(
    session: AsyncSession, exercise_id: int, *, variant: int, attempts: int
) -> Question:
    """Return the question of a new try, and lock the exercise until the commit.

    `attempts` is the number of attempts before this try. Thus, a double click cannot
    add two attempts.
    """
    exercise = await session.get(
        Exercise, exercise_id, populate_existing=True, with_for_update=True
    )
    count = select(func.count(col(Completion.id)))
    count = count.where(Completion.exercise_id == exercise_id)
    if exercise is None or (await session.exec(count)).one() != attempts:
        raise VariantChangedError
    return seen_variant(exercise, variant)


def shuffle(question: Question) -> Question:
    if not isinstance(question, MultipleChoiceQuestion):
        return question
    choices = random.sample(question.choices, len(question.choices))  # noqa: S311
    return question.model_copy(update={"choices": tuple(choices)})


def describe_question(question: Question) -> str:
    return question.model_dump_json(exclude={"answer_type", "solution_latex"})


def _choices(question: Question) -> int:
    """The number of choices. The other types of questions have none."""
    return len(question.choices) if isinstance(question, MultipleChoiceQuestion) else 0


def _identity(question: Question) -> tuple[str, frozenset[str]]:
    choices = question.choices if isinstance(question, MultipleChoiceQuestion) else ()
    return question.text.strip(), frozenset(choice.text.strip() for choice in choices)


def _accept(answer: QuestionAnswer, old: Question) -> Question:
    if len(answer.choices) != _choices(old):
        raise ValueError(f"The question must have {_choices(old)} choices.")
    return shuffle(answer.convert())


async def _run(
    script: str,
    seed: int,
    old: Question,
    seconds: int | None = None,
    *,
    is_calculation: bool,
) -> Question:
    output = await run_script(script, seed, seconds)
    if len(output) > MAX_QUESTION_LENGTH:
        raise ValueError("The question is too long.")
    answer_type = CalculationAnswer if is_calculation else QuestionAnswer
    answer = answer_type.model_validate_json(output)
    check_texts(json.loads(output))
    if isinstance(answer, QuestionAnswer):
        return _accept(answer, old)
    question = answer.convert()
    await check_solution(question)
    return question


def _digits(solution: str) -> int:
    """The significant digits of a number. A formula has no digits to count."""
    number = re.fullmatch(r"-?([\d.]+)([eE].*)?", solution)
    return len(number[1].replace(".", "").lstrip("0")) if number else MIN_DIGITS


async def write_script(
    context: ConceptContext,
    question: Question,
    difficulty: int,
    *notes: str,
    is_calculation: bool = False,
) -> tuple[str, Question]:
    """Return a tested script for this question, and its first output.

    For a calculation, the learner types the answer to an open question, and the app
    checks it."""

    async def accept(answer: ScriptAnswer) -> tuple[str, Question]:
        outputs = []
        for seed in range(SCRIPT_TESTS):
            try:
                output = await _run(
                    answer.script,
                    seed,
                    question,
                    MAX_TEST_TIME,
                    is_calculation=is_calculation,
                )
                outputs.append(output)
            except (ScriptError, ValueError) as error:
                raise ValueError(f"Test {seed} of the script failed: {error}") from None
        if len({_identity(output) for output in outputs}) < MIN_DIFFERENT:
            raise ValueError("The script gives too few different questions.")
        if all(
            isinstance(output, CalculationQuestion)
            and output.tolerance
            and _digits(output.solution) < MIN_DIGITS
            for output in outputs
        ):
            raise ValueError(
                "All solutions have few digits. If the learner must round, give "
                "`solution` with 6 significant digits. If the solutions are exact, "
                "set `tolerance` to 0."
            )
        return answer.script, outputs[0]

    return await ask(
        [
            {
                "role": "system",
                "content": CALCULATION_PROMPT if is_calculation else SCRIPT_PROMPT,
            },
            {
                "role": "user",
                "content": "\n\n".join(
                    [
                        *context.describe_briefly(),
                        f"Exercise, difficulty {difficulty} of 5:\n"
                        + describe_question(question),
                        *notes,
                    ]
                ),
            },
        ],
        ScriptAnswer,
        accept,
        role="writer",
        has_formulas=False,
    )


async def make_variant(exercise_id: int) -> None:
    """Replace the present variant. If this fails, the present variant stays."""
    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        exercise = await session.get(Exercise, exercise_id)
    if exercise is None or exercise.report is not None:
        return
    if exercise.script is None:
        variant = await _ask_variant(exercise)
    elif await can_run_scripts():
        variant = await _run_until_new(exercise, exercise.script)
    else:
        return
    async with AsyncSession(get_engine()) as session:
        row = await session.get(Exercise, exercise_id, with_for_update=True)
        if row and row.report is None and row.variant_number == exercise.variant_number:
            row.show(variant)
            await session.commit()


def _is_new(variant: Question, exercise: Exercise) -> bool:
    old = {_identity(exercise.question), _identity(exercise.present_variant)}
    return _identity(variant) not in old


async def _run_until_new(exercise: Exercise, script: str) -> Question:
    for _ in range(MAX_SEEDS):
        seed = random.randrange(2**31)  # noqa: S311
        try:
            variant = await _run(
                script,
                seed,
                exercise.question,
                is_calculation=isinstance(exercise.question, CalculationQuestion),
            )
        except (ScriptError, ValueError) as error:
            logger.warning(
                "Exercise %s: the seed %d is not usable: %s", exercise.id, seed, error
            )
            continue
        if _is_new(variant, exercise):
            return variant
    raise ScriptError(f"The script gave no new question for {MAX_SEEDS} seeds.")


async def _ask_variant(exercise: Exercise) -> Question:
    context = await load_context(exercise.concept_id)

    def accept(answer: VariantAnswer) -> Question:
        question = QuestionAnswer(**answer.model_dump(exclude={"solution"}))
        variant = _accept(question, exercise.question)
        if not _is_new(variant, exercise):
            raise ValueError("The question is not new.")
        return variant

    content = [
        *context.describe_briefly(),
        f"First variant, difficulty {exercise.difficulty} of 5:\n"
        + describe_question(exercise.question),
    ]
    if exercise.variant:
        content.append(f"Present variant:\n{describe_question(exercise.variant)}")
    if choices := _choices(exercise.question):
        content.append(f"Write a multiple-choice question with {choices} choices.")
    else:
        content.append("Write an open question. `choices` is an empty list.")
    return await ask(
        [
            {"role": "system", "content": VARIANT_PROMPT},
            {"role": "user", "content": "\n\n".join(content)},
        ],
        VariantAnswer,
        accept,
        role="recipe",
    )
