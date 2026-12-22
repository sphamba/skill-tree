"""Checks a number or a formula without an LLM. See ADR 0023."""

import asyncio
import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from api.models.exercise import CalculationQuestion
from api.services.answer_parser import UnreadableAnswerError, parse_answer
from api.services.sandbox import (
    ENVIRONMENT,
    PACKAGES,
    PYTHON_COMMAND,
    ScriptError,
    read_output,
)

logger = logging.getLogger(__name__)

TIMEOUT = 15  # seconds
PARALLEL_CHECKS = 2
BACKEND = Path(__file__).resolve().parents[2]
COMMAND = [*PYTHON_COMMAND, "-m", "api.services.answer_comparison"]

FORM_FEEDBACK = {
    "expanded": "The value is correct, but the form is not. Write a sum without "
    "products of parentheses, and combine equal terms.",
    "factored": "The value is correct, but the form is not. Write a product, and "
    "factor each part completely.",
    "simplified": "The value is correct, but you can write it in a simpler form.",
}


class ComparisonError(ValueError):
    """The comparison did not finish, so the answer is not correct and not wrong."""

    def __init__(self) -> None:
        super().__init__(
            "The app cannot compare this answer with the solution. Write it in a "
            "simpler form, and try again."
        )


@lru_cache
def check_limit() -> asyncio.Semaphore:
    return asyncio.Semaphore(PARALLEL_CHECKS)


async def check_answer(
    question: CalculationQuestion, text: str
) -> tuple[bool, str | None]:
    """Tell if the answer is correct, with a feedback if only its form is wrong."""
    parse_answer(text, question.symbols)
    result = await _compare(question, text)
    if result["value"] and not result["form"]:
        return False, FORM_FEEDBACK[question.form]
    return result["value"], None


async def check_solution(question: CalculationQuestion) -> None:
    """Refuse a solution that the app does not accept as an answer."""
    result = await _compare(question, None)
    if not result["value"]:
        raise ValueError(
            f"The app cannot compare answers with the solution {question.solution!r}."
        )
    if not result["form"]:
        raise ValueError(
            f"The solution {question.solution!r} does not have the form "
            f"{question.form!r}."
        )


async def _compare(
    question: CalculationQuestion, answer: str | None
) -> dict[str, bool]:
    data = question.model_dump(include={"solution", "symbols", "tolerance", "form"})
    async with check_limit():
        process = await asyncio.create_subprocess_exec(
            *COMMAND,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=ENVIRONMENT | {"PYTHONPATH": f"{PACKAGES}{os.pathsep}{BACKEND}"},
            start_new_session=True,
        )
        try:
            output = await read_output(
                process, json.dumps(data | {"answer": answer}), TIMEOUT
            )
        except ScriptError as error:
            logger.warning("No result for an answer: %s", error)
            raise ComparisonError from None
    result = json.loads(output)
    if problem := result.get("problem"):
        raise UnreadableAnswerError(problem)
    return result
