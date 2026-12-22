"""Reads a number or a formula that a learner types. See ADR 0023.

The text makes only a tree of `Node`. This module does not use sympy, so it is safe
and fast enough for each key press.
"""

import cmath
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

MAX_LENGTH = 200
MAX_DEPTH = 20
MAX_DIGITS = 30
MAX_EXPONENT = 1000
MAX_BASE = 1000

FUNCTIONS: dict[str, Callable[[complex], complex]] = {
    "sqrt": cmath.sqrt,
    "abs": abs,
    "ln": cmath.log,
    "sin": cmath.sin,
    "cos": cmath.cos,
    "tan": cmath.tan,
    "asin": cmath.asin,
    "acos": cmath.acos,
    "atan": cmath.atan,
    "sinh": cmath.sinh,
    "cosh": cmath.cosh,
    "tanh": cmath.tanh,
}
OTHER_NAMES = {
    "arcsin": "asin",
    "arccos": "acos",
    "arctan": "atan",
    "Abs": "abs",
}
"""The last one is how sympy writes it."""
FUNCTION_NAMES = {*FUNCTIONS, *OTHER_NAMES, "exp", "log"}
CONSTANTS: dict[str, complex] = {"pi": math.pi, "e": math.e, "i": 1j}

GREEK = {
    "α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon",
    "ζ": "zeta", "η": "eta", "θ": "theta", "κ": "kappa", "λ": "lambda", "μ": "mu",
    "µ": "mu", "ν": "nu", "ξ": "xi", "ρ": "rho", "σ": "sigma", "τ": "tau",
    "φ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega", "Γ": "Gamma", "Δ": "Delta",
    "Θ": "Theta", "Λ": "Lambda", "Σ": "Sigma", "Φ": "Phi", "Ψ": "Psi", "Ω": "Omega",
}  # fmt: skip
SIGNS = str.maketrans(
    dict.fromkeys("×·⋅∙∗", "*")
    | dict.fromkeys("−–—", "-")
    | dict.fromkeys("÷∕⁄", "/")
    | {"[": "(", "]": ")", "∣": "|", "√": " sqrt ", "π": " pi "}
    | {letter: f" {name}" for letter, name in GREEK.items()}
)
SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")

NUMBER = re.compile(r"((?:\d+(?:[.,]\d*)?|[.,]\d+))(?:[eE]([+-]?\d+))?", re.ASCII)
WORD = re.compile(r"[A-Za-z]+(?:_[A-Za-z0-9]*)?|_\w*", re.ASCII)
SYMBOL = re.compile(r"[A-Za-z]+(?:_[A-Za-z0-9]+)?", re.ASCII)
LOGARITHM = re.compile(r"log_?(\d+)", re.ASCII)
FUNCTION_POWER = re.compile(r"\s*\^\s*(?:(\d+)|\(\s*(\d+)\s*\))", re.ASCII)

HINTS = {
    "=": "Write only the value, without “=”.",
    "±": "Write one value, without “±”.",
    "%": "Do not write “%”. If no unit shows, write 0.5 for 50 percent.",
    ")": "A parenthesis closes, but it does not open.",
    "\\": "Write the answer without LaTeX, for example 3/4 or sqrt(2).",
}


class UnreadableAnswerError(ValueError):
    """The message is for the learner."""


@dataclass(frozen=True)
class Node:
    """A part of an answer.

    `kind` is number, constant, symbol, add, multiply, divide, power, negative, or call.
    `value` is the text of a number, or a name. A logarithm has the name `log_` with its
    base.
    """

    kind: str
    value: str = ""
    parts: tuple[Node, ...] = ()


def check_symbols(symbols: Sequence[str]) -> None:
    for name in symbols:
        if not SYMBOL.fullmatch(name):
            raise ValueError(
                f"{name!r} is not a valid symbol. Use letters, and a possible index "
                "after `_`, for example x, omega or v_0."
            )
        if name in FUNCTION_NAMES or name == "pi":
            raise ValueError(f"The symbol {name!r} already has a different meaning.")
    if len({name.replace("_", "") for name in symbols}) < len(symbols):
        raise ValueError("Two symbols are almost equal.")


def parse_answer(text: str, symbols: Sequence[str] = ()) -> Node:
    if len(text) > MAX_LENGTH:
        raise UnreadableAnswerError(
            f"The answer is longer than {MAX_LENGTH} characters."
        )
    text = re.sub(
        "[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+", lambda m: f"^({m[0].translate(SUPERSCRIPTS)})", text
    )
    text = re.sub("[₀₁₂₃₄₅₆₇₈₉]+", lambda m: f"_{m[0].translate(SUBSCRIPTS)}", text)
    text = text.translate(SIGNS).replace("**", "^")
    if not text.strip():
        raise UnreadableAnswerError("The answer is empty.")
    node = _Parser(text, symbols).parse()
    _measure(node)
    return node


class _Parser:
    def __init__(self, text: str, symbols: Sequence[str]) -> None:
        self.text = text
        self.position = 0
        self.depth = 0
        self.in_bars = False
        self.symbols = symbols
        names = {name: Node("constant", name) for name in CONSTANTS}
        for name in symbols:
            # The learner can write x1 for x_1.
            names[name] = names[name.replace("_", "")] = Node("symbol", name)
        self.names = names
        self.words = sorted({*names, *FUNCTION_NAMES}, key=len, reverse=True)

    def parse(self) -> Node:
        node = self.sum()
        if char := self.next():
            raise self.unknown(char)
        return node

    def next(self) -> str:
        """The next character that is not a space, or an empty text."""
        while self.position < len(self.text) and self.text[self.position].isspace():
            self.position += 1
        return self.text[self.position : self.position + 1]

    def take(self, chars: str) -> str:
        char = self.next()
        if not char or char not in chars:
            return ""
        self.position += 1
        return char

    def match(self, pattern: re.Pattern[str]) -> re.Match[str] | None:
        if match := pattern.match(self.text, self.position):
            self.position = match.end()
        return match

    def word(self) -> str:
        """The longest known name at this position, or an empty text."""
        self.next()
        return next(
            (word for word in self.words if self.text.startswith(word, self.position)),
            "",
        )

    def unknown(self, char: str) -> UnreadableAnswerError:
        if WORD.match(self.text, self.position):
            # Show the full word, also if it starts with a known name.
            start = re.search(r"[A-Za-z]*$", self.text[: self.position])
            match = WORD.match(self.text, start.start() if start else self.position)
            assert match  # noqa: S101
            names = ", ".join(self.symbols)
            return UnreadableAnswerError(
                f"The app does not know “{match[0]}”. "
                + (
                    f"You can use these symbols: {names}."
                    if names
                    else "The answer is a number, without a unit."
                )
            )
        return UnreadableAnswerError(
            HINTS.get(char, f"The app cannot read “{char}” at this position.")
        )

    def enter(self) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise UnreadableAnswerError("The answer has too many levels.")

    def sum(self) -> Node:
        self.enter()
        terms = []
        sign = self.take("+-")
        while True:
            term = self.product()
            terms.append(Node("negative", parts=(term,)) if sign == "-" else term)
            sign = self.take("+-")
            if not sign:
                break
        self.depth -= 1
        return terms[0] if len(terms) == 1 else Node("add", parts=tuple(terms))

    def product(self) -> Node:
        node = self.signed()
        while True:
            if sign := self.take("*/"):
                kind = "multiply" if sign == "*" else "divide"
                node = Node(kind, parts=(node, self.signed()))
                continue
            char = self.next()
            if char.isdecimal():
                raise UnreadableAnswerError(
                    "Write a sign before a number, for example x*2, x^2 or 3*4. Write "
                    "a number without spaces."
                )
            if char == "(" or (char == "|" and not self.in_bars) or self.word():
                node = Node("multiply", parts=(node, self.power()))
                continue
            return node

    def signed(self) -> Node:
        is_negative = False
        while sign := self.take("+-"):
            is_negative ^= sign == "-"
        node = self.power()
        return Node("negative", parts=(node,)) if is_negative else node

    def power(self) -> Node:
        base = self.atom()
        if not self.take("^"):
            return base
        self.enter()
        node = Node("power", parts=(base, self.signed()))
        self.depth -= 1
        return node

    def atom(self) -> Node:
        char = self.next()
        if char == "(":
            return self.group()
        if char == "|":
            return Node("call", "abs", (self.group(bars=True),))
        if match := self.match(NUMBER):
            return self.number(match)
        if LOGARITHM.match(self.text, self.position) or self.word() in FUNCTION_NAMES:
            return self.call()
        if word := self.word():
            return self.name(word)
        if char:
            raise self.unknown(char)
        raise UnreadableAnswerError("The answer is not complete.")

    def group(self, *, bars: bool = False) -> Node:
        self.position += 1
        outside, self.in_bars = self.in_bars, bars
        node = self.sum()
        if not self.take("|" if bars else ")"):
            if char := self.next():
                raise self.unknown(char)
            raise UnreadableAnswerError(
                "An absolute value is not closed."
                if bars
                else "A parenthesis is not closed."
            )
        self.in_bars = outside
        return node

    def number(self, match: re.Match[str]) -> Node:
        mantissa, exponent = match[1].replace(",", "."), int(match[2] or 0)
        if self.position < len(self.text) and self.text[self.position] in ".,":
            raise UnreadableAnswerError(
                "A number has one decimal sign, and no signs between the thousands."
            )
        if len(mantissa) > MAX_DIGITS:
            raise UnreadableAnswerError("A number has too many digits.")
        if abs(exponent) > MAX_EXPONENT:
            raise _too_large()
        mantissa = mantissa.removesuffix(".")
        if mantissa.startswith("."):
            mantissa = f"0{mantissa}"
        return Node("number", f"{mantissa}e{exponent}" if match[2] else mantissa)

    def name(self, word: str) -> Node:
        start = self.position
        self.position += len(word)
        following = self.text[self.position : self.position + 1]
        if following == "_":
            self.position = start
            raise self.unknown(word)
        return self.names[word]

    def call(self) -> Node:
        """A function with parentheses, or without them, for example sin 2x."""
        if match := self.match(LOGARITHM):
            if not 2 <= int(match[1]) <= MAX_BASE:
                raise UnreadableAnswerError(
                    f"The base of a logarithm must be from 2 to {MAX_BASE}."
                )
            name = f"log_{int(match[1])}"
        else:
            word = self.word()
            self.position += len(word)
            name = OTHER_NAMES.get(word, word)
            if name == "log":
                raise UnreadableAnswerError(
                    "Write ln(x) for the natural logarithm, or log_10(x) with the base."
                )
        exponent = self.match(FUNCTION_POWER)
        if self.next() == "^":
            raise UnreadableAnswerError(
                f"Write the power after the value: {name}(x)^2. For an inverse "
                "function, write asin(x), acos(x) or atan(x)."
            )
        self.enter()
        argument = self.argument(name)
        self.depth -= 1
        node = (
            Node("power", parts=(Node("constant", "e"), argument))
            if name == "exp"
            else Node("call", name, (argument,))
        )
        if exponent:
            power = Node("number", exponent[1] or exponent[2])
            node = Node("power", parts=(node, power))
        return node

    def argument(self, name: str) -> Node:
        char = self.next()
        if char == "(" or (char == "|" and not self.in_bars):
            return self.atom()
        node: Node | None = None
        while node is None or name != "sqrt":
            word = self.word()
            is_number = node is None and NUMBER.match(self.text, self.position)
            is_name = word and word not in FUNCTION_NAMES
            if not (is_number or is_name):
                break
            part = self.atom() if name == "sqrt" else self.power()
            node = Node("multiply", parts=(node, part)) if node else part
        if node is None:
            raise UnreadableAnswerError(
                f"Put the value of {name} in parentheses, for example {name}(2)."
            )
        return node


def _too_large() -> UnreadableAnswerError:
    return UnreadableAnswerError("A number or a power is too large or too small.")


def _measure(node: Node) -> tuple[complex | None, float]:
    """Refuse powers that need too much time or memory. Return the approximate value, if
    there is one, and the highest power."""
    measured = [_measure(part) for part in node.parts]
    values = [value for value, _ in measured if value is not None]
    degree = max((degree for _, degree in measured), default=1)
    value: complex | None = None
    if node.kind == "power" and measured[1][0] is not None:
        exponent = abs(measured[1][0])
        degree = measured[0][1] * max(1, exponent)
        if exponent > MAX_EXPONENT or degree > MAX_EXPONENT:
            raise _too_large()
    if len(values) == len(measured):
        try:
            value = _calculate(node, values)
        except OverflowError:
            raise _too_large() from None
        except ZeroDivisionError, ValueError:
            return None, degree
        if value is None:
            return None, degree
        is_lost = node.kind == "power" and value == 0 != values[0]
        if not cmath.isfinite(value) or is_lost:
            raise _too_large()
    return value, degree


def _calculate(node: Node, values: list[complex]) -> complex | None:
    match node.kind:
        case "number":
            return complex(float(node.value))
        case "constant":
            return CONSTANTS[node.value]
        case "add":
            return sum(values)
        case "negative":
            return -values[0]
        case "multiply":
            return values[0] * values[1]
        case "divide":
            return values[0] / values[1]
        case "power":
            return values[0] ** values[1]
        case "call" if node.value.startswith("log_"):
            return cmath.log(values[0], int(node.value.removeprefix("log_")))
        case "call":
            return complex(FUNCTIONS[node.value](values[0]))
    return None


def symbol_latex(name: str) -> str:
    letters, _, index = name.partition("_")
    if letters in GREEK.values():
        letters = f"\\{letters}"
    elif len(letters) > 1:
        letters = rf"\mathrm{{{letters}}}"
    if index:
        letters += f"_{{{index}}}" if len(index) == 1 else rf"_{{\mathrm{{{index}}}}}"
    return letters


def to_latex(node: Node) -> str:
    """Write the tree as the app read it, without a simplification."""
    parts = node.parts
    match node.kind:
        case "number":
            mantissa, _, exponent = node.value.partition("e")
            return rf"{mantissa} \cdot 10^{{{exponent}}}" if exponent else mantissa
        case "constant":
            return r"\pi" if node.value == "pi" else node.value
        case "symbol":
            return symbol_latex(node.value)
        case "add":
            text = to_latex(parts[0])
            for part in parts[1:]:
                if part.kind == "negative":
                    text += f" - {_in_group(part.parts[0], 'add', 'negative')}"
                else:
                    text += f" + {_in_group(part, 'negative')}"
            return text
        case "negative":
            return f"-{_in_group(parts[0], 'add', 'negative')}"
        case "multiply":
            left = _in_group(parts[0], "add", "negative")
            right = _in_group(parts[1], "add", "negative")
            has_sign = _starts_with_number(parts[1])
            return rf"{left} {r'\cdot ' if has_sign else ''}{right}"
        case "divide":
            return rf"\frac{{{to_latex(parts[0])}}}{{{to_latex(parts[1])}}}"
        case "power":
            base, exponent = parts[0], to_latex(parts[1])
            if base.kind == "call" and base.value not in ("sqrt", "abs"):
                name, argument = to_latex(base).split(r"\left(", 1)
                return rf"{name}^{{{exponent}}}\left({argument}"
            kinds = ["add", "negative", "multiply", "divide", "power"]
            if base.kind == "number" and "e" in base.value:
                kinds.append("number")
            return f"{_in_group(base, *kinds)}^{{{exponent}}}"
    argument = to_latex(parts[0])
    if node.value == "sqrt":
        return rf"\sqrt{{{argument}}}"
    if node.value == "abs":
        return rf"\left|{argument}\right|"
    name, _, base = node.value.partition("_")
    if name in ("asin", "acos", "atan"):
        name = f"arc{name[1:]}"
    return rf"\{name}{f'_{{{base}}}' if base else ''}\left({argument}\right)"


def _in_group(node: Node, *kinds: str) -> str:
    text = to_latex(node)
    return rf"\left({text}\right)" if node.kind in kinds else text


def _starts_with_number(node: Node) -> bool:
    if node.kind in ("multiply", "power"):
        return _starts_with_number(node.parts[0])
    return node.kind in ("number", "divide")
