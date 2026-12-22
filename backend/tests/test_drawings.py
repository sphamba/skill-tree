import json
import re
from collections.abc import Iterable
from typing import Any

import pytest
from openai import OpenAIError
from openai.types.chat import ChatCompletionMessageParam

from api.services import drawings, llm
from api.services.drawings import (
    COLORS,
    Kind,
    center,
    draw,
    place_labels,
    render,
    sanitize,
)
from api.services.llm import InvalidAnswerError

START = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">'
BOX = '<rect x="20" y="20" width="120" height="50" rx="8" stroke="line"/>'
LINE = '<line x1="20" y1="90" x2="200" y2="90" stroke="theme" marker-end="arrow"/>'
PNG = b"\x89PNG"


def diagram(content: str) -> str:
    return f"{START}{content}</svg>"


def test_sanitize_keeps_a_good_drawing() -> None:
    label = '<text x="80" y="51" text-anchor="middle">a &lt; b<tspan dy="20">c</tspan>'
    svg = sanitize(
        "diagram",
        diagram(f"<!-- plan --><g transform='translate(5, 0)'>{BOX}{label}</text></g>"),
    )
    assert "plan" not in svg
    assert 'stroke="var(--drawing-line)"' in svg
    assert 'fill="var(--drawing-text)">a &lt; b<tspan dy="20">c</tspan></text>' in svg
    assert 'stroke-width="3"' in svg


def test_each_drawing_has_its_own_arrow_ids() -> None:
    first, second = (sanitize("diagram", diagram(LINE + end)) for end in ("", BOX))
    marker = first.partition('<marker id="')[2].partition('"')[0]
    assert f'marker-end="url(#{marker})"' in first
    assert marker not in second


@pytest.mark.parametrize(
    "content",
    [
        "<script>alert(1)</script>",
        '<script xmlns="http://www.w3.org/1999/xhtml">alert(1)</script>',
        "<style>* { fill: red }</style>",
        '<a href="https://example.com"><rect/></a>',
        '<image href="https://example.com/a.png"/>',
        '<use href="#a"/>',
        "<foreignObject><p>Text</p></foreignObject>",
        '<animate attributeName="href" to="javascript:alert(1)"/>',
        '<filter id="a"/>',
        '<linearGradient id="a"/>',
        '<rect fill="url(https://example.com)"/>',
        '<rect fill="red"/>',
        '<rect width="100%"/>',
        '<path d="M0 0" stroke="line" marker-end="url(#a)"/>',
        '<g transform="matrix(1 0 0 1 0 0)"/>',
    ],
)
def test_sanitize_rejects_content(content: str) -> None:
    with pytest.raises(ValueError, match="not permitted|incorrect value"):
        sanitize("diagram", diagram(BOX + content))


@pytest.mark.parametrize(
    ("svg", "problem"),
    [
        (f'<!DOCTYPE svg [<!ENTITY a "b">]>{diagram("&a;")}', "DOCTYPE"),
        (f'<?xml version="1.0"?>{diagram(BOX)}', "processing"),
        (diagram('<?xml-stylesheet href="a.css"?>'), "processing"),
        (diagram("&a;"), "XML has an error: undefined entity"),
        (diagram("<g>"), "XML has an error"),
        (diagram(""), "empty"),
        ("<p/>", "root"),
        (diagram(BOX).replace("400 300", "9 9"), "root"),
        (diagram(BOX * 150), "elements"),
        (diagram(" " * 20_000), "characters"),
    ],
)
def test_sanitize_rejects_document(svg: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        sanitize("diagram", svg)


@pytest.mark.parametrize(
    "attribute",
    [
        'onload="alert(1)"',
        'style="fill: red"',
        'class="q-btn"',
        'id="app"',
        'xmlns:x="http://www.w3.org/1999/xlink" x:href="#a"',
        'stroke-width="9"',
        'marker-end="arrow"',
    ],
)
def test_sanitize_removes_attributes(attribute: str) -> None:
    box = BOX.replace("<rect", f"<rect {attribute}")
    root = diagram(box).replace("<svg", f"<svg {attribute}", 1)
    assert sanitize("diagram", root) == sanitize("diagram", diagram(BOX))


def test_an_arrow_has_a_visible_line() -> None:
    line = LINE.replace('stroke="theme"', "")
    expected = LINE.replace("theme", "line")
    assert 'stroke="var(--drawing-line)"' in sanitize("diagram", diagram(line))
    assert render("diagram", sanitize("diagram", diagram(line))) == render(
        "diagram", sanitize("diagram", diagram(expected))
    )


def label(text: str, x: int, y: int, fill: str = "text") -> str:
    return f'<text x="{x}" y="{y}" text-anchor="middle" fill="{fill}">{text}</text>'


def place(content: str) -> tuple[str, list[str]]:
    return place_labels("diagram", sanitize("diagram", diagram(content)))


def test_a_good_label_does_not_move() -> None:
    svg, problems = place(BOX + label("Good", 80, 51))
    assert not problems
    assert "translate" not in svg


@pytest.mark.parametrize(
    "labels",
    [label("On a line", 200, 73), label("One", 300, 100) + label("Two", 304, 104)],
)
def test_a_label_moves_to_a_free_position(labels: str) -> None:
    svg, problems = place(BOX.replace("120", "300") + labels)
    assert not problems
    assert 'transform="translate(' in svg


def test_a_label_without_a_free_position_is_a_problem() -> None:
    _, problems = place(BOX.replace("120", "40") + label("Much too wide", 40, 50))
    assert len(problems) == 1
    assert problems[0].startswith('The label "Much too wide" (x ')


@pytest.mark.parametrize(
    ("area", "first", "expected"),
    [
        ('fill="theme"', "text", "background"),
        ('fill="theme" fill-opacity="0.15"', "background", "text"),
    ],
)
def test_a_label_gets_a_visible_color(area: str, first: str, expected: str) -> None:
    box = BOX.replace("<rect", f"<rect {area}")
    svg, problems = place(box + label("Text", 80, 51, first))
    assert not problems
    assert re.search(rf'<text [^>]*fill="var\(--drawing-{expected}\)"', svg)


def test_an_invisible_label_is_a_problem() -> None:
    _, problems = place(BOX + label("Text", 80, 51, "background"))
    assert problems == ['The label "Text" is not visible.']


def test_center_moves_the_content() -> None:
    svg = center("diagram", sanitize("diagram", diagram(BOX)))
    assert '<g transform="translate(120 105)">' in svg
    with pytest.raises(ValueError, match="not visible"):
        center("diagram", sanitize("diagram", diagram('<g><path d="M0 0"/></g>')))


def test_icon_has_no_text() -> None:
    with pytest.raises(ValueError, match="<text> is not permitted"):
        sanitize("icon", f'{ICON}<text x="5" y="20">A</text></svg>')


def test_render_replaces_all_color_names(monkeypatch: pytest.MonkeyPatch) -> None:
    shapes = "".join(f'<circle r="9" fill="{name}"/>' for name in COLORS)
    svg = sanitize("diagram", diagram(shapes + LINE))
    images = render("diagram", svg), render("diagram", svg, {**COLORS, "theme": "#000"})
    assert all(image.startswith(PNG) for image in images)
    assert images[0] != images[1]

    rendered: list[str] = []
    monkeypatch.setattr(
        drawings.resvg_py,
        "svg_to_bytes",
        lambda svg_string, **_: rendered.append(svg_string) or PNG,
    )
    render("diagram", svg)
    assert "var(" not in rendered[0]
    assert all(color in rendered[0] for color in COLORS.values())


def test_labels_do_not_need_system_fonts() -> None:
    def image(text: str) -> bytes:
        return drawings.resvg_py.svg_to_bytes(
            svg_string=f'{START}<text x="9" y="50">{text}</text></svg>',
            skip_system_fonts=True,
            font_files=[str(drawings.FONT)],
            font_family="DejaVu Sans",
        )

    assert len({image(""), image("a"), image("λ"), image("∈"), image("→")}) == 5


class FakeModel:
    def __init__(self, *answers: tuple[list[str], str] | Exception) -> None:
        self.answers = list(answers)
        self.conversation: list[Any] = []
        self.calls = 0

    async def complete(
        self, messages: Iterable[ChatCompletionMessageParam], *, role: str, **_: Any
    ) -> str:
        assert role == "drawer"
        self.conversation = list(messages)
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        problems, svg = answer
        return json.dumps({"problems": problems, "svg": svg})


def drawn(content: str) -> str:
    return center("diagram", place(content)[0])


async def draw_with(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> str:
    monkeypatch.setattr(llm, "complete", model.complete)
    return await draw("diagram", "A box")


@pytest.mark.anyio
async def test_llm_accepts_the_image(monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeModel(([], diagram(BOX)), ([], ""))
    assert await draw_with(monkeypatch, model) == drawn(BOX)
    image = model.conversation[-1]["content"][1]["image_url"]["url"]
    assert image.startswith("data:image/png;base64,")


@pytest.mark.anyio
async def test_llm_corrects_the_drawing(monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeModel(
        ([], diagram("<image/>")),
        # The first valid drawing is an answer to a message without an image.
        ([], diagram(BOX)),
        (["No arrow"], diagram(BOX + LINE)),
    )
    assert await draw_with(monkeypatch, model) == drawn(BOX + LINE)
    problems = [
        message["content"][0]["text"]
        for message in model.conversation
        if message["role"] == "user" and isinstance(message["content"], list)
    ]
    assert "<image> is not permitted" in problems[0]
    assert problems[1] == "This is the rendered image. Is it good?"


@pytest.mark.anyio
async def test_limit_keeps_the_last_valid_drawing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invalid = (["Bad"], "<p/>")
    model = FakeModel(([], diagram(BOX)), (["Bad"], diagram(LINE)), *[invalid] * 5)
    assert await draw_with(monkeypatch, model) == drawn(LINE)
    assert model.calls == 1 + drawings.MAX_CORRECTIONS

    model = FakeModel(*[invalid] * 7)
    with pytest.raises(InvalidAnswerError, match="root"):
        await draw_with(monkeypatch, model)
    assert model.calls == 1 + drawings.MAX_CORRECTIONS


@pytest.mark.anyio
async def test_service_error_keeps_the_valid_drawing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = FakeModel(([], diagram(BOX)), OpenAIError("Timeout"))
    assert await draw_with(monkeypatch, model) == drawn(BOX)
    with pytest.raises(OpenAIError):
        await draw_with(monkeypatch, FakeModel(OpenAIError("Timeout")))


@pytest.mark.anyio
async def test_unreadable_label_is_not_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unreadable = diagram(BOX.replace("120", "40") + label("Much too wide", 40, 50))
    model = FakeModel(([], unreadable), ([], ""), ([], unreadable))
    with pytest.raises(InvalidAnswerError, match='The label "Much too wide"'):
        await draw_with(monkeypatch, model)

    model = FakeModel(([], unreadable), ([], diagram(BOX)), ([], ""))
    assert await draw_with(monkeypatch, model) == drawn(BOX)


@pytest.mark.anyio
async def test_tabs_in_the_svg_need_no_correction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = FakeModel(([], diagram(f"\n\t{BOX}\n")), ([], ""))
    assert await draw_with(monkeypatch, model) == drawn(BOX)
    assert model.calls == 2


@pytest.mark.parametrize("kind", ["diagram", "icon"])
def test_prompt_has_no_unfilled_fields(kind: Kind) -> None:
    assert "{" not in drawings.prompt(kind)
