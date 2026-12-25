# 0010: Data model

## Context

The app builds a tree of concepts from documents, and generates lessons and exercises for each concept. It must show where each concept comes from, and know when to repeat it.

## Decision

```mermaid
erDiagram
    subject }o--o{ source : uses
    subject ||--o{ ingestion : has
    source ||--o{ ingestion : has
    ingestion ||--o{ ingestion_page : has
    source_part ||--o{ ingestion_page : has
    subject ||--o{ theme : has
    theme ||--o{ concept : groups
    concept }o--o{ concept : "has parent"
    concept }o--o{ concept : "has prerequisite"
    concept ||--o| lesson : has
    lesson ||--o{ lesson_page : has
    concept ||--o{ exercise : has
    source ||--o{ source_part : has
    source_part ||--o{ source_image : contains
    concept |o--o{ source_reference : has
    lesson_page |o--o{ source_reference : has
    exercise |o--o{ source_reference : has
    source_part |o--o{ source_reference : "text range"
    source_image |o--o{ source_reference : image
    concept |o--o{ completion : records
    lesson |o--o{ completion : records
    exercise |o--o{ completion : records
```

### Graph

- A concept belongs to one theme, and a theme belongs to one subject.
- Parents are in the same theme. Prerequisites are in a different theme of the same subject. Composite foreign keys with the theme ids enforce these rules.
- One function in `api/services/concepts.py` adds a parent or a prerequisite, according to the themes of the two concepts.
- A database trigger refuses each link that makes a cycle, also in direct SQL. It permits diamonds, where two paths go to the same concept.
- Parents are also prerequisites, and are not stored two times.
- `concept.from_sources` is false for a concept that the sources mention but do not explain. See [0013](0013-llm-ingestion.md).
- Generated content uses the language of the subject, and the [writing style](0024-writing-style.md) of the app.

### Lessons and exercises

- Each [lesson](0017-lessons.md) page has a short Markdown text and exactly one illustration. The source of a diagram is an [SVG drawing](0014-drawings.md).
- A text links to a concept with its id, for example `[derivative](concept:42)`.
- An exercise has an answer type (multiple choice, open, or a [number or formula](0023-number-and-formula-answers.md)), a first variant, and a present [variant](0022-exercise-variants.md). It can have a script that makes the variants.
- Illustrations and exercises are JSON. The column type `ValidatedJSON` validates them with Pydantic on each write and read. The JSON contains the discriminators `type` and `answer_type`, and PostgreSQL generated columns expose them for queries.

### References

- A reference links a concept, a lesson page or an exercise to a text range or an image of a source page.
- A text range is a start and a length in the text of a source part. Text on two pages needs two references.
- The database refuses the deletion of a source that has references. The API also refuses it while an open [ingestion](0013-llm-ingestion.md) uses the source.
- The deletion of a subject deletes its themes, concepts, lessons, exercises, completions and ingestions. `api/services/subjects.py` stops their work before the deletion. The sources stay in the library.

### Completions

- Each completion of a concept, lesson or exercise is one row with a date. The count and the last date come from these rows.
- An exercise attempt stores the score, the confidence and the "I don't know" marker separately.
- The answer is not stored, because the progress needs only the result. The browser has the text and the drawing, and shows them with the feedback.
- An exercise is passed if one of its attempts has a score of 0.8 or more. A later failure does not change this, so a completed concept stays completed. It only comes back sooner. See [0020](0020-repetition.md).
- A concept is completed if it has one or more exercises and all are passed. `api/services/completions.py` contains these rules, and the API returns the result.

### Scoring

| Answer | Score | Scored by |
| --- | --- | --- |
| Multiple choice | 1 if the selection is exactly the set of correct choices, or else 0 | Backend |
| Number or formula | 1 if the value and the necessary form are correct, or else 0 | Backend |
| Text, drawing, or both, for an open question | From 0 to 1, with a short feedback in the language of the subject | LLM, with the reference answer |
| "I don't know" | 0 | Backend |

- The API returns an exercise without its solution and its script. The response to an attempt contains the solution and the references of the exercise, because the source passages can show the solution.
- The LLM gets the text of the learner as data in a JSON object, and the drawing as an image. It must not follow instructions in them.
- The feedback to a drawing starts with what the LLM read, so that the learner can see a reading error. A part that the LLM cannot read gets no score.
- A drawing is a base64 field of the JSON request, because the drawings are small and one request format is then sufficient for all answers.
- A wrong drawing does not make the score of a correct text lower, but the feedback says what is wrong in the drawing. The LLM gives one score for the text alone and one for the full answer, and the code uses the higher one. With only one score, the LLM gave 0.5 to a correct text with a wrong drawing, also when the prompt did not permit it.
- A drawing has a maximum of 2048 by 2048 pixels, so that handwriting on a large canvas stays readable. The browser enlarges a small drawing up to two times, to a maximum of 1024 pixels. It sends a drawing between 1024 and 2048 pixels at its own size, and makes a larger one smaller without a message.
- The browser sends WebP, which is approximately 1.6 times smaller than PNG for a full page. A browser that cannot write WebP, such as Safari, sends PNG. The backend accepts both, in a request of a maximum of 4 MiB. In a test, a full page of 2048 by 2048 pixels needed 1.2 to 2.1 MiB in base64 as WebP, and 1.9 to 3.9 MiB as PNG. The backend reads the size before it decodes the pixels.
- The scorer gets a new PNG on a white background, because all LLM servers can read PNG. Thus, a transparent drawing is readable if its lines are dark.
- A drawing without lines is not an answer.
- No database transaction is open during the LLM call. If the call fails, the attempt is not saved.

### Exercise sessions

- A session contains the exercises of a concept that are not passed. If all are passed, it contains all of them, so that the learner can practice again.
- An exercise that is not passed goes to the end of the session, until the learner passes it or stops. It comes back with a new variant if one is ready. The question never changes while the learner reads or answers it.
- The result shows the questions that the learner answered.
- The result shows the average score of the first tries, because the learner saw the solution before the next tries.
- The browser keeps the session. The API saves each attempt immediately, so a new session continues with the exercises that are not passed.
- The tree shows a concept as locked while the learner misses a concept that it needs. The learner can open it, and the page shows what to learn first.
- A concept that is not completed does not lock a concept if another completed requirement needs it, directly or through more steps. The completed requirement shows that the learner knows it. For example, B needs A, C needs B, and D needs B and C. If only C is completed, D is available and B stays locked.
- A concept without a source has the status "outside" until it has exercises. Then the learner can do it, and it can be the next concept. It never blocks other concepts, because a request for its content must not lock a concept that was available.

## Consequences

- A new exercise or illustration type needs no new table. Direct SQL writes bypass the JSON validation.
- The formula for the [repetition](0020-repetition.md) can change, and it applies to past attempts.
- A concept without exercises is never completed. The progress of a theme counts a concept that the sources do not explain only if it has exercises.
- A new exercise makes a completed concept incomplete until the learner passes it.
- The answers of the learner and the feedback of the LLM are not stored. An attempt cannot be scored again.
- The same concept in two subjects has two rows, with separate lessons and progress.
- Two transactions that change the graph of the same subject run one after the other, because the trigger locks the subject.
- The database cannot find concepts without references.
- The text of a source part must not change, because the references use positions in it.
