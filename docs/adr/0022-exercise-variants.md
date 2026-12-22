# 0022: Variants of exercises

## Context

A learner does the same exercise many times: after a failure, in "Practice again", and in each [repetition](0020-repetition.md). If the question is always the same, the learner remembers the answer and not the idea. The solution shows after each attempt, so this occurs immediately.

## Decision

```mermaid
flowchart LR
    attempt[Attempt] --> result[Result with the solution]
    attempt --> task[Background task]
    task -->|With a script| sandbox[Script with a new seed]
    task -->|Without a script| llm[LLM call]
    sandbox --> present[(Present variant)]
    llm --> present
    present --> next[Next try]
```

### Data

| Column of `exercise` | Content |
| --- | --- |
| `question` | The first variant. Only a correction changes it. |
| `script` | The Python script that makes the variants, or nothing |
| `variant` | The present variant. It is empty while the first variant is the present one. |
| `previous_variant` | The variant before the present one |
| `variant_number` | The number of the present variant. It increases with each change. |

- An exercise keeps its row and its attempts through all variants. Its progress and its repetition thus do not depend on the variants.
- Old variants are not stored, because an attempt stores only the score.

### Attempts

- An attempt contains the number of the variant that the learner saw. The score and the solution are for this variant.
- The previous variant is also permitted, because a new variant can become ready while the learner reads the old one. An older number gets the status 409, and the page shows the present question.
- An attempt also contains the number of attempts that the learner saw. If a different attempt was faster, for example after a double click, the status is 409. The variant number alone is not sufficient, because the learner can try the same variant again.

### Next variant

- Each attempt starts a background task that makes the next variant, also if the learner passed. One exercise has a maximum of one task.
- The learner never waits. If the new variant is not ready, or if it failed, the present variant comes again. The next attempt starts a new task.
- The task is not stored. After a restart, the next attempt starts it.
- The new variant must have the answer type and the number of choices of the first one. It must be different from the first and the present variant.

### Two types

The writer of the exercises marks each question whose answer the values determine. These get a script. A calculation in a script is always correct if the script is correct, and it needs no LLM call. For all other questions, an LLM writes each variant.

**Script**

- A second call for each exercise writes the script, not the call that writes the five exercises. Python code in a large JSON answer has many problems with backslashes. An error in one script also does not repeat the full answer, and the calls run in parallel.
- The [sandbox](0019-script-sandbox.md) runs each script with 10 seeds before the app accepts it. All outputs must be valid, and 7 must be different. A run of more than 10 seconds is refused. The errors go back to the LLM. After three failures, the exercise has no script.
- The first output of the script becomes the first variant.
- The output is JSON with the structure of an exercise. The app examines it as text from an unknown source: the structure, the length, control characters, LaTeX, equal choices, and one or more correct choices. For a number or a formula, it also examines the solution.
- A seed with an incorrect output is skipped. After five seeds without a new question, the present variant stays.
- If the sandbox does not work, new exercises get no script. Exercises with a script keep their present variant.

**LLM**

- The [role](0005-model-services.md) `recipe` writes the variant. It gets the first and the present variant, the [glossary](0024-writing-style.md), the concept, the language and the passages, but not the lesson. This is 1,000 to 2,500 input tokens, and the glossary.
- The LLM writes the question, solves it, and then writes the choices or the reference answer.
- The default effort is `low`. In a test without reasoning, two of five open questions had an incorrect fact. Seven variants with the effort `low` had no errors, and each needed 13 to 35 seconds. The learner does not wait for this time.

### Types of questions

Two or more of the five exercises of a concept are multiple choice, and one or more are open. If the concept teaches a calculation, the others can have a [number or a formula](0023-number-and-formula-answers.md) as the answer. The writer writes such an exercise as an open question, and the script makes the exact solution.

### Reports of errors

- The writer gets the variant that the learner saw, and its origin: the script or the first variant.
- It corrects the cause. If only the variant from the LLM is wrong, the app removes only this variant. If the first variant or the script is wrong, the app replaces it. A new script has the same tests as the first script.
- If the sandbox does not work, an exercise with an incorrect script loses the script, and the LLM writes its next variants.
- An exercise with a number or a formula also gets a new script. Without a sandbox, it becomes an open question.
- After a correction, a task makes a new variant.
- The exercise keeps its attempts, because they are for different variants in all cases.

### Alternatives

| Alternative | Reason against it |
| --- | --- |
| A row for each variant | The progress needs the exercise and not the variant. The rows have no other use. |
| Many variants in advance | They cost LLM calls for exercises that the learner possibly never repeats. |
| Variants during the request of the learner | The learner waits for the LLM. |
| A script for each exercise | A script can change the values of a question, but not its meaning. |

## Consequences

- Each attempt of an exercise without a script costs one LLM call.
- No person examines a variant. An error can only be found by the learner, with a report.
- Fast tries can show the same question two times.
- A downgrade of the database keeps only the first variants.
