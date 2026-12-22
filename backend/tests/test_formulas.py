import json
from pathlib import Path
from typing import Any

import pytest

from api.config import get_settings
from api.models.source import TextBox
from api.models.types import Box
from api.services import llm
from api.services.conversion import ConvertedPage, PageState
from api.services.formulas import add_latex

pytestmark = pytest.mark.anyio

BLOCKS = ["Before", "$$St = ∑ A (3)$$", "Between", "$$x2$$", "After"]


def make_page(number: int, blocks: list[str]) -> ConvertedPage:
    box = Box(left=0, top=0, right=1, bottom=1)
    text_boxes = []
    start = 0
    for block in blocks:
        text_boxes.append(TextBox(start=start, end=start + len(block), box=box))
        start += len(block) + 2
    return ConvertedPage(
        page_number=number,
        text="\n\n".join(blocks),
        text_boxes=text_boxes,
        image=f"{number}.jpg",
        pictures=[],
    )


def block_texts(page: ConvertedPage) -> list[str]:
    return [page.text[block.start : block.end] for block in page.text_boxes]


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    answers: list[dict[str, str]] = []

    async def complete(*_: Any, **__: Any) -> str:
        formulas = answers.pop(0)
        return json.dumps(
            {"formulas": [{"key": n, "latex": x} for n, x in formulas.items()]}
        )

    get_settings.cache_clear()
    monkeypatch.setattr(llm, "complete", complete)
    return answers


async def test_latex_replaces_only_the_formulas(
    answers: list[dict[str, str]], tmp_path: Path
) -> None:
    (tmp_path / "1.jpg").write_bytes(b"image")
    answers += [{"F3": "x"}, {"F1": r"S^t = \sum A \tag{3}", "F3": "x^{2}"}]
    pages = [make_page(1, BLOCKS), make_page(2, ["No formula"])]
    states = [PageState.CONVERTED] * 2
    first, second = await add_latex(pages, tmp_path, states)
    assert states == [PageState.PREPARED] * 2
    latex = [r"$$S^t = \sum A \tag{3}$$", "$$x^{2}$$"]
    expected = ["Before", latex[0], "Between", latex[1], "After"]
    assert block_texts(first) == expected
    assert first.text == "\n\n".join(expected)
    assert second == pages[1]
    assert not answers


@pytest.mark.parametrize("latex", ["", "$x$", "x^{2", r"\begin{cases} 1", "\nu"])
async def test_invalid_latex_keeps_the_raw_text(
    answers: list[dict[str, str]], tmp_path: Path, latex: str
) -> None:
    (tmp_path / "1.jpg").write_bytes(b"image")
    answers += [{"F1": latex, "F3": "x"}] * llm.MAX_ATTEMPTS
    page = make_page(1, BLOCKS)
    assert await add_latex([page], tmp_path, [PageState.CONVERTED]) == [page]
