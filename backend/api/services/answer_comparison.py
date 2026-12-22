"""Compares an answer with a solution. `answer_check` starts this as a separate process,
because sympy can need much time and memory for some expressions. See ADR 0023.
"""

import json
import math
import random
import resource
import sys
from collections.abc import Iterator, Sequence

import sympy
from sympy import Basic, Expr

from api.services.answer_parser import Node, UnreadableAnswerError, parse_answer

DIGITS = 30
EQUAL_DIGITS = 20
ZERO = 10**-100
"""A smaller number is a rounding error."""
POINTS = 24
MIN_POINTS = 4
MAX_MEMORY = 1024**3
TEN = Node("number", "10")

type Numbers = dict[Basic, Basic | float]


def to_sympy(node: Node) -> Expr:
    parts = [to_sympy(part) for part in node.parts]
    match node.kind:
        case "number":
            return sympy.Rational(node.value)
        case "constant":
            return {"pi": sympy.pi, "e": sympy.E, "i": sympy.I}[node.value]
        case "symbol":
            return sympy.Symbol(node.value, real=True)
        case "add":
            return sympy.Add(*parts)
        case "negative":
            return -parts[0]
        case "multiply":
            return parts[0] * parts[1]
        case "divide":
            return parts[0] / parts[1]
        case "power":
            return parts[0] ** parts[1]
    if node.value.startswith("log_"):
        return sympy.log(parts[0], int(node.value.removeprefix("log_")))
    names = {"ln": "log", "abs": "Abs"}
    return getattr(sympy, names.get(node.value, node.value))(parts[0])


def compare(
    answer: Node, solution: Node, symbols: Sequence[str], tolerance: float
) -> bool:
    left, right = to_sympy(answer), to_sympy(solution)
    for expression in (left, right):
        if expression.has(sympy.nan, sympy.zoo, sympy.oo, -sympy.oo):
            raise UnreadableAnswerError(
                "The answer has no value, for example because it divides by zero."
            )
    if not symbols:
        values = _value(left, {}), _value(right, {})
        if values[0] is not None and values[1] is not None:
            return _is_near(values[0], values[1], tolerance)
        return _is_equal(left, right)
    roots = _roots(left) | _roots(right)
    real, complex_ = 0, []
    for point in _points(symbols):
        values = _value(left, point), _value(right, point)
        if values[0] is None or values[1] is None:
            continue
        is_near = _is_near(values[0], values[1], 0)
        if any(map(sympy.im, values)) or not all(
            _is_positive(root, point) for root in roots
        ):
            # An equal form can be different here, for example ln(x^2) and 2ln(x).
            complex_.append(is_near)
        elif is_near:
            real += 1
        else:
            return False
    if real == 0 and False in complex_:
        return False
    return (real or len(complex_)) >= MIN_POINTS or _is_equal(left, right)


def _roots(expression: Expr) -> set[Expr]:
    """The parts that must be positive, so that a root or a logarithm is real."""
    powers = expression.atoms(sympy.Pow)
    bases = {part.base for part in powers if not part.exp.is_integer}
    return bases | {part.args[0] for part in expression.atoms(sympy.log)}


def _is_positive(expression: Expr, point: Numbers) -> bool:
    value = _value(expression, point)
    return value is not None and not sympy.im(value) and bool(sympy.re(value) >= 0)


def _is_equal(left: Expr, right: Expr) -> bool:
    result = sympy.simplify(left - right).equals(0)
    if result is None:
        raise ArithmeticError("The comparison has no result.")
    return result


def _points(symbols: Sequence[str]) -> Iterator[Numbers]:
    """Small values come first. Each second point is positive, as many quantities."""
    # The same answer must always get the same result.
    values = random.Random(0)  # noqa: S311
    for index in range(POINTS):
        scale = 10 ** (index * 3 // POINTS)
        signs = (1, -1) if index % 2 else (1,)
        yield {
            sympy.Symbol(name, real=True): sympy.Rational(
                values.choice(signs) * values.randint(1, 996) * scale, 997
            )
            for name in symbols
        }


def _value(expression: Expr, point: Numbers) -> Expr | None:
    try:
        value = expression.evalf(DIGITS, subs=point)
        parts = value.as_real_imag()
    except ArithmeticError, ValueError, TypeError:
        return None
    is_number = all(part.is_Number and part.is_finite for part in parts)
    return value if is_number else None


def _is_near(answer: Expr, solution: Expr, tolerance: float) -> bool:
    if max(abs(answer), abs(solution)) < ZERO:
        return True
    accepted = tolerance * (1 + 1e-9) or 10**-EQUAL_DIGITS
    return bool(abs(answer - solution) <= accepted * abs(solution))


def has_form(answer: Node, solution: Node, form: str) -> bool:
    if form == "any":
        return True
    if not all(_is_reduced(node) for node in _nodes(answer)):
        return False
    match form:
        case "expanded":
            return _is_expanded(answer)
        case "factored":
            return _is_factored(answer)
    return _size(answer) <= _size(solution) + 1


def _nodes(node: Node) -> Iterator[Node]:
    yield node
    for part in node.parts:
        yield from _nodes(part)


def _terms(node: Node) -> list[Node]:
    if node.kind == "negative":
        return _terms(node.parts[0])
    if node.kind == "add":
        return [term for part in node.parts for term in _terms(part)]
    return [node]


def _fraction(node: Node) -> tuple[list[Node], list[Node]]:
    """The factors of the numerator and of the denominator."""
    if node.kind == "negative":
        return _fraction(node.parts[0])
    if node.kind not in ("multiply", "divide"):
        return [node], []
    (top, bottom), (other_top, other_bottom) = map(_fraction, node.parts)
    if node.kind == "divide":
        other_top, other_bottom = other_bottom, other_top
    return top + other_top, bottom + other_bottom


def _bases(factors: list[Node]) -> list[Node]:
    return [part.parts[0] if part.kind == "power" else part for part in factors]


def _is_integer(node: Node) -> bool:
    return node.kind == "number" and node.value.isdecimal()


def _is_reduced(node: Node) -> bool:
    """Tell if the numbers are calculated, and equal terms and factors combined."""
    match node.kind:
        case "add":
            return len(_terms(node)) == len(sympy.Add.make_args(to_sympy(node)))
        case "power" if all(_is_integer(part) for part in node.parts):
            return node.parts[0] == TEN
        case "call" if node.value == "sqrt" and _is_integer(node.parts[0]):
            return to_sympy(node).is_Pow
        case "multiply" | "divide":
            top, bottom = _fraction(node)
            numbers = [
                [part for part in factors if part.kind == "number"]
                for factors in (top, bottom)
            ]
            bases = _bases(
                [part for part in top + bottom if part.kind not in ("number", "add")]
            )
            if max(map(len, numbers)) > 1 or len(set(bases)) < len(bases):
                return False
            if all(numbers) and all(_is_integer(part) for [part] in numbers):
                numerator, denominator = (int(part.value) for [part] in numbers)
                return denominator != 1 and math.gcd(numerator, denominator) == 1
    return True


def _is_expanded(node: Node) -> bool:
    tops = (_fraction(term)[0] for term in _terms(node))
    return all(base.kind != "add" for top in tops for base in _bases(top))


def _is_factored(node: Node) -> bool:
    top, bottom = _fraction(node)
    return all(map(_is_irreducible, _bases(top + bottom)))


def _is_irreducible(node: Node) -> bool:
    if node.kind != "add":
        return True
    content, factors = sympy.factor_list(to_sympy(node))
    is_one = len(factors) == 1 and factors[0][1] == 1
    return is_one and not (content.is_integer and abs(content) > 1)


def _size(node: Node) -> int:
    """The number of numbers and names. A root counts as a power, and a power of ten
    is a part of a number."""
    if node.kind == "number":
        return node.value != "1"
    if node.kind == "power" and node.parts[0] == TEN and _is_integer(node.parts[1]):
        return 0
    own = node.kind in ("constant", "symbol", "call")
    return own + sum(_size(part) for part in node.parts)


def check(data: dict) -> dict[str, bool]:
    """Tell if the value and the form are correct. Without an answer, tell if the app
    accepts the solution and refuses a different value."""
    symbols, tolerance = data["symbols"], data["tolerance"]
    solution = parse_answer(data["solution"], symbols)
    if data["answer"] is None:
        higher = (solution, Node("call", "abs", (solution,)), Node("number", "1"))
        different = Node("add", parts=higher)
        return {
            "value": compare(solution, solution, symbols, tolerance)
            and not compare(different, solution, symbols, tolerance),
            "form": has_form(solution, solution, data["form"]),
        }
    answer = parse_answer(data["answer"], symbols)
    is_correct = compare(answer, solution, symbols, tolerance)
    return {
        "value": is_correct,
        "form": is_correct and has_form(answer, solution, data["form"]),
    }


def main() -> None:
    # macOS refuses a limit for the address space.
    if sys.platform != "darwin":
        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
    try:
        result: dict[str, object] = {**check(json.load(sys.stdin))}
    except UnreadableAnswerError as error:
        result = {"problem": str(error)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
