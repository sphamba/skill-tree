# 0013: Ingestion with an LLM orchestrator

## Context

The app builds the skill tree from documents. A document can be longer than the context of an LLM, and the results must agree with the concepts that are already in the subject.

## Decision

```mermaid
flowchart LR
    source[Source parts] --> read["Calls for groups of pages (parallel)"]
    read --> results[(Page results)]
    results --> orchestrator["Orchestrator (sections in parallel)"]
    orchestrator <--> draft[(Draft)]
    draft --> revision[Last revision]
    revision --> themes[Themes]
    themes --> writer["Concept descriptions (parallel)"]
    writer --> review{Review}
    review -- condense --> revision
    review -- approve --> tables[(Subject tables)]
    review -- reject --> rejected[Rejected]
    tables --> content[Missing lessons and exercises]
    content --> icons[Missing icons]
```

### Page calls

- One LLM call reads a group of consecutive pages with a fresh context: the numbered text blocks, the titles of the previous sections, and the adjacent text of the neighbor pages.
- A group has a maximum of 16,000 characters. A page image counts as 3,000 characters, because it uses approximately the same number of tokens. Thus, a group has 2 to 4 dense pages or approximately 10 pages of an e-book, and the input of a call stays below approximately 7,000 tokens. A page that is longer than the limit has its own call.
- The call contains the page image only if the text is possibly not sufficient: the page has pictures, display formulas, tables, unknown characters, or little text. An empty page needs no call.
- The answer lists a maximum of three main ideas, and the exercises. Each one cites the numbers of its text blocks or images. The numbers continue through the group. The code refuses a missing number, and converts the numbers to references with the page and the position.
- The code saves one result for each page. A concept is in the result of the first page that it cites.
- `PARALLEL_CALLS` limits the [calls to all services](0005-model-services.md). It is also the number of page groups in work, so that the images of a long document are not all in memory.

### Orchestrator

- The orchestrator processes the page results of a section in page order. One call gets the results of consecutive pages with a maximum of 24 concepts and exercises together, an outline of the tree (keys, titles and links), and the full text of a maximum of 30 similar concepts. It never gets the page text.
- A long document has a maximum of four sections with the same number of page groups. A section has 10 or more groups, so a short document has only one. The sections go into the same draft at the same time. The calls of one section run one after the other, because adjacent pages have related concepts. When adjacent pages went into the draft at the same time, the tree of a long document contained some concepts and themes two times.
- The code applies each answer to the present draft, which can be newer than the outline in the call. If two calls add a concept with the same title, the code makes one concept with the references of both.
- The orchestrator gets the best number of new concepts for its pages: one for 8,000 characters, and one or more. This is a text of 5 to 15 minutes for each concept. Without this number, a long document gave twice as many concepts.
- Embeddings of "title: description" find the similar concepts.
- The orchestrator has no access to the database. It gets text, and returns JSON.
- The orchestrator returns only changes: new concepts, updates, merges, and the use of each page result. The code applies them to a copy of the draft. It checks the keys, cycles, titles, that each requirement exists, and that no page result is forgotten.
- A call gets a list of the problems in its answer, and can correct it two times.
- After the last page, one more call improves the full structure. It also merges small concepts if the draft has many more than the best number.
- Then a short call makes the final themes. It gets the titles, the pages of each concept and the headings of the document with their pages, and returns each theme with the keys of its concepts. The code checks that each new concept has one theme, that approved concepts do not move, and that a theme has two or more concepts (not for a document with four or fewer new concepts). Without this step, the sections of a long document gave several small themes about the same topic. If the answer stays invalid, the draft keeps its themes.
- The themes follow the chapters or the main sections of the document. A theme has no maximum number of concepts. A chapter with one or two concepts goes to the chapter with the nearest topic. The LLM finds the chapters in the list of headings, because docling gives all headings the same level and many documents have no PDF outline. For a document of 981 pages, this list has approximately 9,000 tokens.
- The code removes the marks of the outline, such as "[nc1]", from the titles of an answer. If the title of a theme is only a key, the code uses the title of the theme with this key, or refuses the answer.
- The orchestrator is a separate [LLM role](0005-model-services.md), so that it can use a stronger model or more reasoning than the page calls. In a test, reasoning in a page call gave the same main concepts and was six times slower. An orchestrator without reasoning kept 71 concepts from 36 pages, with many duplicates.

### Concept descriptions

- After the last revision, the writer writes the description of each new concept: one call for each concept, with a [glossary](0024-writing-style.md) of the draft, the title, the description of the orchestrator, and the passages.
- An edited description of an approved concept with new references also gets a call, with the approved description. Outside concepts keep the description of the orchestrator.
- The draft lists the concepts with a final description in `written`. A change of the title, description or references removes the concept from the list. Thus, a condensation or a resumed ingestion writes only the necessary descriptions.
- The ingestion stays in the step `reading` or `condensing` during these calls. Each description is saved immediately. `revised` prevents a second revision when the ingestion continues.
- If an answer stays invalid, the concept keeps the description of the orchestrator.

### Draft

- The draft is JSON in the `ingestion` table, and is saved after each call of the orchestrator. The subject does not change before the approval.
- A draft can add concepts, and can add to or edit approved concepts. It cannot move, merge or remove approved concepts, so that the progress of the learner stays valid.
- The user approves or rejects the full draft, or condenses it to a maximum number of new concepts. The orchestrator then merges related concepts, and the references and links move to the merged concept.
- The approval writes all tables in one transaction.
- The subject keeps the link to a rejected document only if a different ingestion of the document was not rejected.
- The source of an open ingestion cannot be deleted.
- A subject can get a document only one time. The API refuses a second ingestion with the status 409, but a document with a rejected draft can be read again.
- A subject has a maximum of one open ingestion, so that two drafts cannot propose the same concepts.
- The [correction of a concept](0017-lessons.md#concepts) is not possible while the subject has an open ingestion, because the draft uses the present concepts. An ingestion can start during a correction. Then the correction stops with an error before it saves, and the learner can try again after the review. A lock on the subject prevents an ingestion that starts during the save.

### Outside concepts

- A document can mention a concept that it does not explain. This concept has `from_sources = false`, and a reference to the passage. It gets a [lesson and exercises](0017-lessons.md) only if the learner requests them.
- It becomes a normal concept when a later document explains it.

### Exercises

- The draft contains only the exercises that are in the document.
- After the approval, one LLM call for each concept adds exercises until the concept has five, with multiple-choice and open questions. The call gets the passages that the concept references. Then the writer writes the missing [lesson](0017-lessons.md).
- If an answer stays invalid, its valid exercises are saved, and the ingestion reports the concept.
- The missing [icons](0014-drawings.md) follow the lessons. An icon that fails does not change the result of the ingestion, but a usage limit pauses it.
- The code mixes the order of the choices, because the LLM frequently puts the correct choice first. Exercises from the document keep their order.

### Execution

- The list of the ingestions contains the number of pages and concepts that are ready. Thus, the frontend can show the progress without the draft.
- During the first step, `GET /api/ingestions/{id}/progress` gives the present activity and one letter for the state of each page. Thus, the answer for 1000 pages is approximately 1 kB. The states come from the memory during the preparation, and from the database after it.
- During the last step, `GET /api/ingestions/{id}/content` gives the state of each concept, in groups by theme. The database gives the states "ready" and "failed", with the same conditions as the numbers in the list of the ingestions. The [work on the lessons](0017-lessons.md) gives the other states.
- An ingestion is a task in the backend process. It continues after a restart, because each page result is in the database. A PostgreSQL advisory lock prevents two runs of the same ingestion.
- If the answer for a group of pages or a batch of results stays invalid, the code divides it into two halves and tries again. A single page with an invalid answer is skipped and reported. The user can read it again.
- After 10 failed pages without a result, the ingestion pauses, because the cause is probably the configuration.
- If a model service is not available, the ingestion pauses with an error until the user resumes it.
- If the [usage limit](0025-claude-code-provider.md) of a subscription is reached, the ingestion pauses at the first refused call, in all steps. The error gives the time of the reset. The finished pages, concepts, lessons and exercises stay, and the user resumes the ingestion after this time.

### Page in the app

- One page follows an ingestion from the first page of the document to the last lesson. It shows the draft in the [skill tree](0018-skill-tree-display.md), with a badge on each new or changed concept.
- The page polls the list of the ingestions. It loads the draft again only if the step, the error or a number of the ingestion changed, because a draft can have several hundred kB.
- During the first step, a closed section contains one dot for each page: waits, text found, prepared, read, in the draft, or failed. The states differ in shape and color, and a legend shows the number of pages in each state. The page numbers are at intervals of 50.
- `src/draft.ts` joins the draft and the tree of the subject. The source viewer calculates the boxes of a draft passage from the text boxes of the page, because the draft contains only the positions in the text.
- After the approval, the page shows the number of concepts that are ready, not the tree. The learner can open the skill tree and start.
- During the last step, the list "Now" shows the concepts in work and what the app does for each one. A concept keeps its line in the list until its work ends, so that the lines do not move. A closed section contains one dot for each concept, in groups by theme, with the shapes and colors of the page dots.
- The step also draws the icons. When all concepts are ready or failed, the page shows this work.

## Consequences

- A change that does not change a number, for example in the last revision, shows only at the next step.
- With a hosted service and 8 parallel calls, a document of 981 pages needs approximately 20 minutes from the upload to the review: 9 minutes for the conversion, 7 for the page calls and the orchestrator, 2 for the revision and the themes, and 1 for the descriptions. This was approximately 160 page and orchestrator calls. The largest input was approximately 8,000 tokens. With the default of 5 calls, this is approximately 20 to 25 minutes, calculated from a document of 36 pages: from the converted pages to the review, it needed 194 and 234 seconds with 8 calls, and 211 and 256 seconds with 5. A short document uses only 1.5 calls at the same time on average.
- The first concepts are in the draft approximately one minute after the conversion. Before that, the user sees no concepts.
- The size of an orchestrator call depends on the number of concepts in the subject, not on the length of the document.
- A concept that continues on the next page is found two times. The orchestrator must combine the results.
- The last revision and the condensation send all concepts of the subject in one call.
- The user cannot edit one concept of a draft.
- The page texts and images go to the configured LLM service.
