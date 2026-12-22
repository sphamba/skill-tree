from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from api.models.exercise import CalculationQuestion
from api.services import answer_check
from api.services.answer_check import ComparisonError, check_answer, check_solution
from api.services.answer_comparison import check
from api.services.answer_parser import (
    MAX_LENGTH,
    UnreadableAnswerError,
    parse_answer,
    to_latex,
)
from api.services.variants import CalculationAnswer

SYMBOLS = ("x", "y", "r", "omega", "x_1")


@pytest.mark.parametrize(
    ("text", "latex"),
    [
        ("1.5", "1.5"),
        ("1,5", "1.5"),
        ("1,000", "1.000"),
        ("1.5e-3", r"1.5 \cdot 10^{-3}"),
        ("1,5*10^-3", r"1.5 \cdot 10^{-3}"),
        ("3/4", r"\frac{3}{4}"),
        ("1/2x", r"\frac{1}{2} x"),
        ("a/b", None),
        ("2x^2y", "2 x^{2} y"),
        ("xy", "x y"),
        ("x**2", "x^{2}"),
        ("[x+1]2", None),
        ("2[x+1]", r"2 \left(x + 1\right)"),
        ("x1", "x_{1}"),
        ("x₁²", "x_{1}^{2}"),
        ("ω r", r"\omega r"),
        ("omega r", r"\omega r"),
        ("2×3·4", r"2 \cdot 3 \cdot 4"),
        ("3−1", "3 - 1"),
        ("√2", r"\sqrt{2}"),
        ("2√(x+1)", r"2 \sqrt{x + 1}"),
        ("2π", r"2 \pi"),
        ("e^(-x)", "e^{-x}"),
        ("exp(-x)", "e^{-x}"),
        ("i+1", "i + 1"),
        ("sin x", r"\sin\left(x\right)"),
        ("sin^2(x)", r"\sin^{2}\left(x\right)"),
        ("ln|x|", r"\ln\left(\left|x\right|\right)"),
        ("log_2(8)", r"\log_{2}\left(8\right)"),
        ("log10(5)", r"\log_{10}\left(5\right)"),
        ("-x^2", "-x^{2}"),
        ("(-2)^2", r"\left(-2\right)^{2}"),
    ],
)
def test_preview_shows_how_the_app_reads_a_text(text: str, latex: str | None) -> None:
    if latex is None:
        with pytest.raises(UnreadableAnswerError):
            parse_answer(text, SYMBOLS)
    else:
        assert to_latex(parse_answer(text, SYMBOLS)) == latex


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "is empty"),
        ("2+", "is not complete"),
        ("(x", "is not closed"),
        ("x)", "does not open"),
        ("x2", "Write a sign before a number"),
        ("1 000", "without spaces"),
        ("1.234,5", "one decimal sign"),
        ("±2", "Write one value"),
        ("x=3", "Write only the value"),
        ("50%", "Do not write “%”"),
        (r"\frac{1}{2}", "without LaTeX"),
        ("log(x)", "log_10"),
        ("sin^-1(x)", "asin"),
        ("f(1,5)", "does not know “f”"),
        ("3 kg", "does not know “kg”"),
        ("z", "You can use these symbols: x, y"),
        ("5!", "cannot read “!”"),
        ("factorial(5)", "does not know “factorial”"),
        ("9^9^9", "too large"),
        ("10^10^10", "too large"),
        ("((x^100)^100)", "too large"),
        ("1e999", "too large"),
        ("1" * 40, "too many digits"),
        ("(" * 50 + "x" + ")" * 50, "too many levels"),
        ("x^" * 50 + "x", "too many levels"),
        ("x" * (MAX_LENGTH + 1), "is longer than"),
        ("__import__('os').system('ls')", "does not know"),
        ("x.__class__", "cannot read"),
        ("lambda: 1", "does not know"),
        ("open('a')", "does not know"),
        ("x if x else y", "does not know"),
        ("\0", "cannot read"),
        ("x\n;import os", "does not know|cannot read"),
    ],
)
def test_unreadable_text_has_a_message(text: str, message: str) -> None:
    with pytest.raises(UnreadableAnswerError, match=message):
        parse_answer(text, SYMBOLS)


def compare(solution: str, answer: str | None, **values: Any) -> tuple[bool, bool]:
    data = {"solution": solution, "answer": answer, "symbols": SYMBOLS}
    result = check(data | {"tolerance": 0, "form": "any"} | values)
    return result["value"], result["form"]


@pytest.mark.parametrize(
    ("solution", "answers", "wrong"),
    [
        ("3/4", ["0.75", "0,75", "6/8", "3*4^-1"], ["0.7501", "-3/4", "4/3"]),
        ("sqrt(2)", ["2/sqrt(2)", "2^(1/2)", "√2"], ["1.4142", "-sqrt(2)"]),
        ("0", ["sin(pi)", "sqrt(3-2sqrt(2))-sqrt(2)+1"], ["0.0001"]),
        ("2+3i", ["3i+2"], ["2-3i", "2"]),
        ("1500", ["1.5*10^3", "1.5e3"], ["1501"]),
        ("(x+1)^2", ["x^2+2x+1", "(1+x)(x+1)"], ["x^2+2x+2", "(x-1)^2", "4"]),
        ("ln(x/y)", ["ln x - ln y"], ["ln(y/x)", "ln x/ln y"]),
        ("ln(x^2)", ["2ln x"], ["ln(x)^2"]),
        ("abs(x)", ["sqrt(x^2)"], ["x"]),
        ("x", [], ["|x|", "sqrt(x^2)", "i x", "x+10^-9"]),
        ("sqrt(x*y)", ["sqrt(x)sqrt(y)"], ["sqrt(x)+sqrt(y)"]),
        ("cos(2x)", ["2cos^2(x)-1", "1-2sin²x"], ["2cos(x)"]),
        ("e^(-x/2)", ["exp(-0.5x)", "1/√(e^x)"], ["e^(-2x)"]),
        ("ln(x-300)", ["ln(x-300)"], ["ln(x-301)"]),
        ("(x+1)^1000", ["(1+x)^1000"], ["(x+1)^999"]),
    ],
)
def test_equal_values_are_correct(
    solution: str, answers: list[str], wrong: list[str]
) -> None:
    assert compare(solution, None) == (True, True)
    assert {answer for answer in answers if not compare(solution, answer)[0]} == set()
    assert {answer for answer in wrong if compare(solution, answer)[0]} == set()


@pytest.mark.parametrize(
    ("answer", "is_correct"),
    [("9.81", 1), ("9.8", 1), ("9.9", 1), ("981/100", 1), ("9.7", 0), ("-9.81", 0)],
)
def test_error_of_a_number(answer: str, is_correct: int) -> None:
    assert compare("9.81", answer, tolerance=0.01, symbols=())[0] == bool(is_correct)


@pytest.mark.parametrize(
    ("form", "solution", "answers", "wrong"),
    [
        (
            "expanded",
            "x^2+5x+6",
            ["6+5x+x^2"],
            ["(x+2)(x+3)", "x(x+5)+6", "x^2+2x+3x+6", "x^2+5x+2*3"],
        ),
        (
            "factored",
            "2(x+1)(x-1)",
            ["2(x-1)*(1+x)", "-2(1-x)(x+1)"],
            ["2(x^2-1)", "2x^2-2", "(2x+2)(x-1)"],
        ),
        ("factored", "(x+1)^2", ["(x+1)(x+1)"], ["x^2+2x+1"]),
        ("simplified", "x+1", ["1+x"], ["(x^2-1)/(x-1)"]),
        ("simplified", "3/4", ["0.75"], ["6/8", "1-1/4"]),
        ("simplified", "2sqrt(2)", ["2*√2"], ["sqrt(8)"]),
        ("simplified", "391", ["391.0"], ["17*23", "400-9"]),
        ("simplified", "1500", ["1.5*10^3"], ["3*500"]),
    ],
)
def test_necessary_form(
    form: str, solution: str, answers: list[str], wrong: list[str]
) -> None:
    assert compare(solution, None, form=form) == (True, True)
    for answer in answers:
        assert compare(solution, answer, form=form) == (True, True), answer
    for answer in wrong:
        assert compare(solution, answer, form=form) == (True, False), answer


@pytest.mark.parametrize("answer", ["1/0", "0/0", "ln(0)", "tan(pi/2)", "x/(x-x)"])
def test_answer_without_a_value(answer: str) -> None:
    with pytest.raises(UnreadableAnswerError, match="has no value"):
        compare("5", answer)


def question(**values: Any) -> CalculationQuestion:
    defaults: dict[str, Any] = {
        "text": "Expand $(x+1)^2$.",
        "solution": "x^2+2*x+1",
        "solution_latex": "x^{2} + 2 x + 1",
        "tolerance": 0,
        "unit": "",
        "symbols": ("x",),
        "form": "expanded",
        "explanation": "Multiply.",
    }
    return CalculationQuestion(**(defaults | values))


@pytest.mark.anyio
async def test_check_in_a_separate_process() -> None:
    assert await check_answer(question(), "1+2x+x²") == (True, None)
    assert await check_answer(question(), "x^2+1") == (False, None)
    is_correct, feedback = await check_answer(question(), "(x+1)^2")
    assert not is_correct and feedback and "The value is correct" in feedback
    with pytest.raises(UnreadableAnswerError, match="has no value"):
        await check_answer(question(), "x/0")
    await check_solution(question())
    with pytest.raises(ValueError, match="does not have the form"):
        await check_solution(question(solution="(x+1)^2"))


@pytest.mark.anyio
@pytest.mark.parametrize("answer", ["e^(e^(e^x))", "2^(2^(2^x))"])
async def test_comparison_that_does_not_finish_is_not_a_wrong_answer(
    monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    monkeypatch.setattr(answer_check, "TIMEOUT", 3)
    with pytest.raises(ComparisonError, match="simpler form"):
        await check_answer(question(solution=answer, form="any"), answer)


@pytest.mark.anyio
async def test_text_never_runs_as_code(tmp_path: Path) -> None:
    file = tmp_path / "file"
    text = f"open('{file}','w')"
    with pytest.raises(UnreadableAnswerError):
        await check_answer(question(), text)
    # The process reads the text with the same parser.
    with pytest.raises(UnreadableAnswerError):
        compare("x", text)
    with pytest.raises(UnreadableAnswerError):
        await check_solution(question(solution=text))
    assert not file.exists()


def output(**values: Any) -> dict[str, Any]:
    defaults = {"question": "What is $1/3$? Round to 3 significant digits."}
    solution = {"solution": "0.333333", "tolerance": 0.01, "unit": " m ", "symbols": []}
    return defaults | solution | {"form": "any", "explanation": "Divide."} | values


def test_output_of_a_script_becomes_a_question() -> None:
    result = CalculationAnswer.model_validate(output()).convert()
    assert (result.solution_latex, result.unit) == ("0.333333", "m")


@pytest.mark.parametrize(
    "values",
    [
        {"solution": r"\frac{1}{3}"},
        {"solution": "log(3)"},
        {"solution": "x"},
        {"solution": "x", "symbols": ["x"]},
        {"tolerance": 0.5},
        {"tolerance": -0.1},
        {"form": "round"},
        {"symbols": ["x y"]},
        {"symbols": ["sin"], "tolerance": 0},
        {"symbols": ["x", "x"], "tolerance": 0},
        {"unit": "m" * 100},
    ],
)
def test_invalid_output_of_a_script(values: dict[str, Any]) -> None:
    with pytest.raises((ValueError, ValidationError)):
        CalculationAnswer.model_validate(output(**values)).convert()
