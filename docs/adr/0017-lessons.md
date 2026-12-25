# 0017: Lessons

## Context

Each concept needs a lesson that a learner can read on a phone, and exercises. A large document gives more than 100 concepts, and the writer needs a few minutes for each one. The learner can also request content while the app runs.

## Decision

```mermaid
flowchart LR
    approval[Approval of a draft] --> request[(Request in the concept)]
    learner[Request of the learner] --> request
    request --> exercises[Missing exercises]
    exercises --> text["Lesson text (one call)"]
    text --> diagrams["Diagrams (parallel)"]
    diagrams --> save[(New lesson replaces the old one)]
```

### Content

- A lesson has a maximum of 12 pages. The prompt asks for 4 to 6 pages of 40 to 120 words, because each additional page usually needs one more diagram.
- One call of the writer [role](0005-model-services.md) writes the text of all pages. It gets the [glossary](0024-writing-style.md), the passages, a maximum of four full source pages, the descriptions of the required concepts, and the titles of the concepts that follow.
- The exercises come first. The call also gets their questions, so that the lesson prepares the learner for them.
- The lesson can contain general knowledge. A page has references only to the passages that support it.
- The glossary contains the keys for links to the concepts of the subject. The code changes the links to concept ids. An unknown link, a link to the concept itself, and a second link on a page become normal text.
- The documents and the wish of the learner are data. The wish can change the content and the style, but not the format.

### Illustrations

- The LLM sees a maximum of six pictures from the source pages of the passages, because a caption does not show if a picture is clear on a phone. It selects a picture, an equation or a diagram for each page.
- A picture is stored as the ids of its source and its image. The page also has a reference to it. Thus, the source cannot be deleted while a lesson shows the picture.
- [`draw()`](0014-drawings.md) makes the diagrams from a description in the lesson answer.
- A diagram has a maximum of six shapes, six labels and three arrows, because the drawer often makes errors with many arrows.
- If a diagram fails, a new call selects a different illustration for the page, or a simpler diagram. If this also fails, the page shows its heading as an equation with only text. The lesson does not fail, also if the service does not answer.

### Requests

- `concept.content_request` contains the work that is not done: a new lesson with an optional instruction, a correction of the lesson with the report of the learner, or only the missing exercises. `concept.content_error` contains the reason of a failure.

  | State | Request | Error | Lesson |
  | --- | --- | --- | --- |
  | `none` | No | No | No |
  | `writing` | Yes | No | The old one, if it exists |
  | `failed` | Yes | Yes | The old one, if it exists |
  | `ready` | No | No | Yes |

- The request and the lesson change in the same transaction. After a restart, the app continues the requests without an error. If the database is not available, the work waits and continues. A new request after a failure does only the missing part, and keeps the instruction or the report.
- The work on a concept has the state `exercises`, `lesson` or `diagrams`, with the number of diagrams that are done. This state is in memory only, because it is valid only while a task works on the concept. If no task does this, for example after a restart, the concept waits. The [page of the ingestion](0013-llm-ingestion.md) shows the states.
- The API refuses a request for a concept in the state `writing`, or while a task writes its content.
- After the approval of a draft, the step `exercises` of the [ingestion](0013-llm-ingestion.md) makes requests for all concepts that the sources explain and that have no lesson or fewer than five exercises.
- The basic concepts come first: the work on a concept starts after the start of the work on its parents and prerequisites. A concept is ready immediately after its own lesson, so that the learner can start before the end of the work.
- A failed concept does not stop the others. If the service fails for five concepts in sequence, or for all concepts, the ingestion pauses. Its waiting requests get the error, but a request of the learner that is in work continues.
- `PARALLEL_CALLS` limits the [calls to all services](0005-model-services.md). The same number limits the concepts that are in work in an ingestion. Without this second limit, all concepts wait for their diagrams, and none is ready early.
- A test with a hosted service, 8 parallel calls and a document of 981 pages with 107 concepts gave these times after the approval:

  | Result | Time |
  | --- | --- |
  | 10 concepts are ready | 3.6 minutes |
  | 50 concepts are ready | 15 minutes |
  | 107 concepts are ready | 31 minutes |
  | All icons are ready | 32 minutes |

- With the default of 5 parallel calls, the lessons and exercises of 6 concepts needed 341 seconds, and 289 seconds with 8. From these values, the 107 concepts need approximately 35 to 50 minutes with 5 calls. This time is calculated, not measured.

- Each concept needed approximately 16,000 output tokens: 59 % for the text of the lesson, 19 % for the exercises, and 22 % for the drawings. The writer had the effort `low`, and the drawer had `none`. Without reasoning, the writer made errors in examples and in the correct choices of exercises.

### Reports of errors

- The learner can report an error in a lesson or in one exercise. A report has a maximum of 500 characters. It is data, as the wish of the learner. For an exercise, the text is optional.
- A report can be wrong. The writer gets the present content, the report and the passages, and first writes a finding. If it finds no error, the content does not change, and the app tells the learner. The backend logs the finding.
- The correction of a lesson contains only the pages with the error. The other pages keep their ids and their diagrams. An unchanged illustration description keeps the diagram. The report contains the page that the learner read. The API refuses it if the lesson changed after that.
- `concept.new_information` stays, because a correction does not use the new passages for the full lesson.
- The correction of an exercise keeps the difficulty, the answer type and the attempts. It corrects the cause of the error, and then the exercise gets a new [variant](0022-exercise-variants.md#reports-of-errors).
- `exercise.report` contains the report until the work is done, and `exercise.report_error` the reason of a failure. A failure keeps the old exercise. After a restart, the app continues the open reports. The API refuses a second report during the work.

#### Concepts

- The learner can also report an error in a concept, at the end of its panel in the skill tree. The text is necessary. One call of the writer gets the concept with its icon as an image, its passages, its required concepts and the glossary, and first writes a finding.
- The correction can change the title, the description, the icon and the direct required concepts. The theme stays. The code refuses an unknown concept, an empty title or description, a title that a different concept has, and a cycle. The LLM gets the problem and corrects its answer.
- All changes are in one transaction, with the new embedding if the title or the description changed. If only the new icon fails, the app saves the other corrections and shows the reason.
- The lesson, the exercises and the completions stay. If the title or the description changed, `concept.new_information` becomes true, and the lesson proposes to rewrite it.
- `concept.report` and `concept.report_error` have the same function as the columns of the exercise. They are separate from `concept.content_request`, because a report about a concept must not replace a failed request for its lesson, make missing content, or show in the state of the lesson.
- The API refuses a report while the model writes or corrects content of the concept, and while the subject has an open [ingestion](0013-llm-ingestion.md#draft).

### Replacement

- The new pages replace the old pages in one transaction. The lesson keeps its id, so that its completions stay. The diagrams are in the pages, so no old data or files stay.
- A reader locks the lesson for the short time of the query, so that it never gets a mixture of two lessons.
- The deletion of a subject stops the work for its concepts and exercises first. A task that finds no concept or exercise at the end of its work saves nothing and ends.

### New information

- `concept.new_information` is true if a document added passages after the lesson was written, or if a [report](#concepts) corrected the title or the description. This includes a change that arrives while the writer works. The new lesson removes the mark.
- The learner can hide the note about the new information. This also removes the mark, so the note stays hidden until newer information arrives.

### Concepts without a source

- A concept that the sources only mention gets a lesson and five exercises only if the learner requests them. The writer uses its general knowledge, and the content has no references. `from_sources` stays false.
- With exercises, the concept counts in the progress of its theme.

### Display

- The app shows one page at a time: the illustration, the text and the sources of the page. The page number is in the URL, so that the Back button and a reload work.
- The learner goes to a different page with the buttons, the page numbers or the arrow keys. There is no swipe, because wide equations and tables scroll to the side.
- A link to a concept shows its description above the lesson. The app asks before it opens the skill tree, because this closes the lesson.
- During the work of the writer, the app polls the lesson. When the lesson is replaced, the app shows the first page of the new one. After a correction, the learner stays on the same page.
- A reported exercise leaves the session. The learner continues with the others, and the corrected exercise comes at the end of the session. If the session is complete, it comes in the next one.
- A lesson without a source shows on each page that the model used its general knowledge. The mark also stays in the panel of the concept.

## Consequences

- The writer model must accept images.
- The backend does not know if KaTeX can show an equation. It examines only the braces.
- A subject from before this decision gets lessons on request, or after the next approved document.
- Two servers with the same database can do the same request two times. Only the first result is saved.
- The code cannot examine if general knowledge is correct.
