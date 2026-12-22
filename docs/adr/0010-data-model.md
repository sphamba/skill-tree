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
- Generated content uses the language of the subject.

### Lessons and exercises

- Each lesson page has a short Markdown text and exactly one illustration.
- A text links to a concept with its id, for example `[derivative](concept:42)`.
- An exercise has an answer type (multiple choice or open) and an origin (fixed, script or prompt). A prompt recipe also contains one computed question, which the no-LLM mode uses.
- Illustrations and exercises are JSON. The column type `ValidatedJSON` validates them with Pydantic on each write and read. The JSON contains the discriminators `type`, `answer_type` and `origin`, and PostgreSQL generated columns expose them for queries.

### References

- A reference links a concept, a lesson page or an exercise to a text range or an image of a source page.
- A text range is a start and a length in the text of a source part. Text on two pages needs two references.
- The database refuses the deletion of a source that has references.

### Completions

- Each completion of a concept, lesson or exercise is one row with a date. The count and the last date come from these rows.
- An exercise attempt stores the score, the confidence and the "I don't know" marker separately.
- Only the latest attempt of an exercise keeps the answer. `api/services/completions.py` records an attempt, clears the older answers, and deletes their drawings.

## Consequences

- A new exercise or illustration type needs no new table. Direct SQL writes bypass the JSON validation.
- The review formula can change, and it applies to past attempts.
- The same concept in two subjects has two rows, with separate lessons and progress.
- Two transactions that change the graph of the same subject run one after the other, because the trigger locks the subject.
- The database cannot find concepts without references.
- The text of a source part must not change, because the references use positions in it.
