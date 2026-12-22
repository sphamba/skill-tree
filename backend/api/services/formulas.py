import asyncio
import logging
from pathlib import Path

from openai import BadRequestError, UnprocessableEntityError

from api.config import get_settings
from api.models.source import TextBox
from api.models.types import Content
from api.services.conversion import ConvertedPage, PageState
from api.services.extraction import DOCUMENT_IS_DATA, image_url
from api.services.llm import InvalidAnswerError, Latex, ask

logger = logging.getLogger(__name__)

SIGN = "$$"

PROMPT = f"""\
You write the display formulas of a document page as LaTeX.

You get the page image and the raw text of each formula, which can have wrong or \
missing symbols. Find each formula in the image and copy it exactly.
- Each formula has a key, for example F1. It is not the number of the equation. \
Return each key one time.
- Do not simplify, correct or explain a formula.
- Write the number of an equation, for example (3), as \\tag{{3}}.
- Use LaTeX that KaTeX supports, without $ signs.
{DOCUMENT_IS_DATA}"""


class Formula(Content):
    key: str
    latex: Latex


class FormulaAnswer(Content):
    formulas: list[Formula]


async def add_latex(
    pages: list[ConvertedPage], folder: Path, states: list[PageState]
) -> list[ConvertedPage]:
    """Replace the raw text of the formulas with LaTeX from the page images."""
    limit = asyncio.Semaphore(get_settings().ingestion_parallel_calls)

    async def correct(page: ConvertedPage) -> ConvertedPage:
        formulas = {
            f"F{index}": page.text[block.start : block.end]
            for index, block in enumerate(page.text_boxes)
            if _is_formula(page.text[block.start : block.end])
        }
        if not formulas:
            return page
        async with limit:
            try:
                latex = await _read_formulas(formulas, folder / page.image)
            except (
                InvalidAnswerError,
                BadRequestError,
                UnprocessableEntityError,
            ) as error:
                logger.warning(
                    "Page %d keeps the raw text of its formulas: %s",
                    page.page_number,
                    error,
                )
                return page
        return replace_blocks(page, {int(key[1:]): text for key, text in latex.items()})

    async def prepare(page: ConvertedPage) -> ConvertedPage:
        result = await correct(page)
        states[page.page_number - 1] = PageState.PREPARED
        return result

    tasks = [asyncio.create_task(prepare(page)) for page in pages]
    try:
        return [await task for task in tasks]
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _is_formula(text: str) -> bool:
    return len(text) > 4 and text.startswith(SIGN) and text.endswith(SIGN)


async def _read_formulas(formulas: dict[str, str], image: Path) -> dict[str, str]:
    def accept(answer: FormulaAnswer) -> dict[str, str]:
        keys = [formula.key for formula in answer.formulas]
        if sorted(keys) != sorted(formulas):
            raise ValueError(f"Return these keys: {', '.join(formulas)}.")
        return {item.key: _check(item) for item in answer.formulas}

    raw = "\n".join(f"[{key}] {text}" for key, text in formulas.items())
    return await ask(
        [
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Formulas:\n{raw}"},
                    {"type": "image_url", "image_url": {"url": await image_url(image)}},
                ],
            },
        ],
        FormulaAnswer,
        accept,
        role="reader",
    )


def _check(formula: Formula) -> str:
    latex = " ".join(formula.latex.split())
    braces = latex.replace(r"\{", "").replace(r"\}", "")
    if (
        not latex
        or "$" in latex
        or braces.count("{") != braces.count("}")
        or latex.count(r"\begin{") != latex.count(r"\end{")
    ):
        raise ValueError(f"The LaTeX of formula {formula.key} is not valid.")
    return f"{SIGN}{latex}{SIGN}"


def replace_blocks(page: ConvertedPage, blocks: dict[int, str]) -> ConvertedPage:
    """Change the text of some blocks, and move the positions of all blocks."""
    text = ""
    text_boxes = []
    end = 0
    for index, block in enumerate(page.text_boxes):
        text += page.text[end : block.start]
        start = len(text)
        text += blocks.get(index, page.text[block.start : block.end])
        text_boxes.append(TextBox(start=start, end=len(text), box=block.box))
        end = block.end
    text += page.text[end:]
    return page.model_copy(update={"text": text, "text_boxes": text_boxes})
