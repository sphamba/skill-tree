# 0023: Number and formula answers

## Context

For a calculation, a multiple-choice question shows the correct result, and an open question needs an LLM to score one number. An exact check is better: it is fast, it always gives the same score, and it operates without an LLM.

## Decision

The answer type `calculation` accepts one number or one formula. The learner types it or draws it, and the app compares it with a solution that a script calculated.

```mermaid
flowchart LR
    text[Typed text] --> parser[Parser]
    drawing[Drawing] --> llm[LLM reads it] --> confirm[Learner confirms the text] --> parser
    parser -->|Formula| preview[Preview]
    parser -->|Check| process[Comparison in a separate process]
    process --> score[Score 1 or 0]
    parser -->|Not readable| message[Message, no attempt]
    process -->|No result| message
```

### Question

| Field | Content |
| --- | --- |
| `solution` | The number or the formula, in the notation of the learner |
| `solution_latex` | The solution as LaTeX. The parser makes it. |
| `tolerance` | The accepted error as a part of the solution, with a maximum of 0.1. It is 0 for integers, exact fractions and formulas. |
| `unit` | Markdown. It shows adjacent to the field, and the learner does not type it. |
| `symbols` | The variables that the learner can use. The page shows them. |
| `form` | `any`, `expanded`, `factored` or `simplified` |
| `explanation` | The steps to the solution. They show after the attempt. |

- Only an exercise with a [script](0022-exercise-variants.md) has this type, because an LLM makes errors in calculations. Without a sandbox, the exercise is an open question.
- The writer uses the type only if the calculation is the skill. A question with more than one value, for example two roots or a matrix, is multiple choice.
- The output of a script is not trusted. The parser of the learner reads the solution. The app also examines that it accepts the solution as an answer in the necessary form, and that it refuses a different value.
- If the learner must round, the question asks for 3 significant digits and the tolerance is 1%. A fixed number of decimal places removes the digits of a small number. The solution itself is not rounded, so a script whose solutions all have less than 5 digits is refused.

### Parser

`api/services/answer_parser.py` is a small parser with a list of permitted signs and functions. It makes a tree of nodes, and never runs text as code. The functions `sympify` and `parse_expr` of sympy use `eval`, so they are not safe for this text.

It refuses a text of more than 200 characters or 20 levels, a number of more than 30 digits, and a value or a power that is too large, for example `9^9^9`.

| Text | Meaning |
| --- | --- |
| `1,5` | 1.5. A comma is always a decimal sign, thus `1,000` is 1. |
| `1 000`, `1.234,5` | Error. A number has no signs between the thousands. |
| `f(1,5)` | Error, because `f` is not known. No function has two arguments. |
| `1/2x` | (1/2)·x, from left to right. The preview shows the fraction. |
| `2x`, `2(x+1)`, `xy`, `x y` | Products |
| `x2` | Error, because it can be x², x₂ or 2x. If the exercise has the symbol `x_2`, it is this symbol. |
| `omega`, `x_1`, `ω`, `x₁` | One symbol. The longest name that the exercise has comes first, then the product of shorter names. |
| `e`, `i`, `pi` | Euler's number, the imaginary unit and π, if the exercise does not use the name as a symbol |
| `1.5e-3`, `2e3` | Powers of ten. `2e` is 2 times Euler's number. |
| `ln x`, `log_2(x)`, `log10(x)` | Logarithms with the base e, 2 and 10 |
| `log(x)` | Error, because the base is different in each field |
| `sin x`, `sin 2x` | sin(x), sin(2x) |
| `sin^2(x)`, `sin²x` | (sin x)². `sin^-1(x)` is an error with a reference to `asin`. |
| Angles | Radians |
| `-x^2`, `2^3^2` | -(x²), 2^(3²) |
| `\|x\|`, `abs(x)` | Absolute value |
| `±`, `x = 3` | Error. The answer is one value. |
| `50%` | Error, because it can be 50 or 0.5 |
| `×`, `·`, `−`, `²`, `√`, `π`, `**`, `[ ]` | The same as `*`, `*`, `-`, `^2`, `sqrt`, `pi`, `^`, `( )` |
| LaTeX | Error with an example of the notation |

An unknown name is an error, and not a wrong answer. The message shows the permitted symbols.

### Comparison

- `api/services/answer_comparison.py` runs in a new process with a limit of 15 seconds and 1 GiB. It needs no sandbox, because it gets only text that it reads with the same parser. sympy can need much time or memory for a short formula, and this must not stop the app.
- Two numbers are compared with 30 digits, or with the tolerance.
- Two formulas are compared with numbers at 24 fixed points. If they are different at a point where all roots and logarithms are real, they are not equal. If they agree at 4 or more points, they are equal. Only if there are not sufficient points, `simplify` of sympy decides.
- If the comparison does not finish, or if the value does not exist, for example `1/0`, the learner gets a message. This is not an attempt.
- If the value is correct but the form is not, the score is 0 and the feedback says so.

| Form | Rule |
| --- | --- |
| `expanded` | No product or power of a sum. Equal terms are combined. |
| `factored` | A product whose parts have no more factors |
| `simplified` | All numbers are calculated, equal terms are combined, and the answer is not longer than the solution. For an exact number, this refuses the calculation as an answer, for example `17*23`. |

### Preview

The backend makes the preview, with the parser that also reads the attempt. A second parser in the browser can read a text in a different way, and then the learner confirms a formula that the app does not check.

- The page sends the request 300 milliseconds after the last key. It ignores the response to an older text.
- The preview does not use the solution, so it does not show if the answer is correct.
- The height is fixed for usual formulas, so that the page does not move while the learner types.

### Drawing

- The [role](0005-model-services.md) `scorer` reads the drawing. It gets the names of the symbols, but not the question or the solution, so that it cannot correct the answer. It copies what it sees.
- The learner sees the drawing, the text and its preview, and can correct the text. The attempt contains only the text.
- A drawing that the model cannot read is not an attempt.
- On a touch screen, the drawing area comes first. In all other cases, the text field comes first. The browser keeps the last choice.

### Alternatives

| Alternative | Reason against it |
| --- | --- |
| Score by an LLM | It is slow, costs a call, and can accept a wrong number. |
| A formula editor in the browser | It is a large dependency, and it is difficult to use on a phone. |
| Comparison only with `simplify` | It is slow, and it does not find all equal forms. |
| Comparison in the sandbox for scripts | The sandbox does not operate on all systems. |

## Consequences

- These exercises can be done without an LLM. Only the drawing needs one.
- Two different formulas that agree at all points are accepted. This needs a difference of less than 10⁻²⁰.
- `simplified` compares the length of the answer with the solution, so an unusual form of the same length is accepted.
- Each check starts a Python process, which needs approximately 0.5 seconds. A maximum of two checks run at the same time.
