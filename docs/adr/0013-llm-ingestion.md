# 0013: Ingestion with an LLM orchestrator

## Context

The app builds the skill tree from documents. A document can be longer than the context of an LLM, and the results must agree with the concepts that are already in the subject.

## Decision

```mermaid
flowchart LR
    source[Source parts] --> read["Page calls (parallel)"]
    read --> orchestrator["Orchestrator (page by page)"]
    orchestrator <--> draft[(Draft)]
    draft --> revision[Last revision]
    revision --> writer["Concept descriptions (parallel)"]
    writer --> review{Review}
    review -- condense --> revision
    review -- approve --> tables[(Subject tables)]
    review -- reject --> rejected[Rejected]
    tables --> content[Missing lessons and exercises]
    content --> icons[Missing icons]
```

### Page calls

- Each page has its own LLM call with a fresh context: the numbered text blocks, the page image, the titles of the previous sections, and the adjacent text of the neighbor pages.
- The answer lists concepts and exercises. Each one cites the numbers of its text blocks or images. The code refuses a missing number, and converts the numbers to references.
- `INGESTION_PARALLEL_CALLS` limits the number of calls at the same time.

### Orchestrator

- The orchestrator processes the page results in page order. It gets an outline of the tree (keys, titles and links), the full text of the most similar concepts, and the results of one page. It never gets the page text.
- Embeddings of "title: description" find the similar concepts.
- The orchestrator has no access to the database. It gets text, and returns JSON.
- The orchestrator returns only changes: new concepts, updates, merges, and the use of each page result. The code applies them to a copy of the draft. It checks the keys, cycles, titles, and that no page result is forgotten.
- A call gets a list of the problems in its answer, and can correct it two times.
- After the last page, one more call improves the full structure.
- The orchestrator is a separate [LLM role](0005-model-services.md), so that it can use a stronger model or more reasoning than the page calls. In a test, reasoning in a page call gave the same main concepts and was six times slower. An orchestrator without reasoning kept 71 concepts from 36 pages, with many duplicates.

### Concept descriptions

- After the last revision, the writer writes the description of each new concept: one call for each concept, with the title, the description of the orchestrator, and the passages. `INGESTION_PARALLEL_CALLS` limits the number of calls at the same time.
- An edited description of an approved concept with new references also gets a call, with the approved description. Outside concepts keep the description of the orchestrator.
- The draft lists the concepts with a final description in `written`. A change of the title, description or references removes the concept from the list. Thus, a condensation or a resumed ingestion writes only the necessary descriptions.
- The ingestion stays in the step `reading` or `condensing` during these calls. Each description is saved immediately. `revised` prevents a second revision when the ingestion continues.
- If an answer stays invalid, the concept keeps the description of the orchestrator.

### Draft

- The draft is JSON in the `ingestion` table, and is saved after each page. The subject does not change before the approval.
- A draft can add concepts, and can add to or edit approved concepts. It cannot move, merge or remove approved concepts, so that the progress of the learner stays valid.
- The user approves or rejects the full draft, or condenses it to a maximum number of new concepts. The orchestrator then merges related concepts, and the references and links move to the merged concept.
- The approval writes all tables in one transaction.
- A subject has a maximum of one open ingestion, so that two drafts cannot propose the same concepts.

### Outside concepts

- A document can mention a concept that it does not explain. This concept has `from_sources = false`, and a reference to the passage. It gets a [lesson and exercises](0017-lessons.md) only if the learner requests them.
- It becomes a normal concept when a later document explains it.

### Exercises

- The draft contains only the exercises that are in the document.
- After the approval, one LLM call for each concept adds exercises until the concept has five, with multiple-choice and open questions. The call gets the passages that the concept references. Then the writer writes the missing [lesson](0017-lessons.md).
- If an answer stays invalid, its valid exercises are saved, and the ingestion reports the concept.
- The missing [icons](0014-drawings.md) follow the lessons. An icon that fails does not change the result of the ingestion.
- The code mixes the order of the choices, because the LLM frequently puts the correct choice first. Exercises from the document keep their order.

### Execution

- The list of the ingestions contains the number of pages and concepts that are ready. Thus, the frontend can show the progress without the draft.
- An ingestion is a task in the backend process. It continues after a restart, because each page result is in the database. A PostgreSQL advisory lock prevents two runs of the same ingestion.
- A page with an answer that stays invalid is skipped and reported. The user can read it again.
- If a model service is not available, the ingestion pauses with an error until the user resumes it.

### Page in the app

- One page follows an ingestion from the first page of the document to the last lesson. It shows the draft in the [skill tree](0018-skill-tree-display.md), with a badge on each new or changed concept.
- The page polls the list of the ingestions. It loads the draft again only if the step, the error or a number of the ingestion changed, because a draft can have several hundred kB.
- `src/draft.ts` joins the draft and the tree of the subject. The source viewer calculates the boxes of a draft passage from the text boxes of the page, because the draft contains only the positions in the text.
- After the approval, the page shows the number of concepts that are ready, not the tree. The learner can open the skill tree and start.

## Consequences

- A change that does not change a number, for example in the last revision, shows only at the next step.
- The size of an orchestrator call depends on the number of concepts in the subject, not on the length of the document.
- A concept that continues on the next page is found two times. The orchestrator must combine the results.
- The last revision and the condensation send all concepts of the subject in one call.
- The user cannot edit one concept of a draft.
- The page texts and images go to the configured LLM service.
