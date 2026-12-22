# TODO

The app generates custom lessons and exercises from the documents of the user, for example PDF files. The lessons and exercises are built around a skill tree of concepts. Learners follow the tree, do the exercises, and repeat them at increasing intervals.

## Database

- [x] Schema for subjects, sources, themes, concepts, lessons, exercises, references and completions
- [ ] Vector index on the embeddings when a table is large
- [ ] Check in a service that each concept has at least one source reference
- [x] Reject cycles in the concept graph
- [ ] Delete the files of deleted rows

## Sources

- [x] Drop documents (PDF and images) in the app
- [x] Install docling
- [x] Ingest documents with docling: page image, text, text boxes, embedding
- [x] Extract diagrams, images and equations from the documents
- [x] Change the name of a document
- [ ] Find sources on the web, or generate content with an LLM
- [ ] Video and audio sources, with extraction of videos for lessons

## Skill tree

- [x] Generate themes and concepts from a source, with a draft that the user approves
- [x] Generate the parent concepts and the prerequisites from other themes
- [x] Generate the lesson and exercises of a concept that the sources mention but do not explain, when the user asks for it. The concept keeps the mark that no source explains it.
- [x] Show the progress of each page during an ingestion
- [x] Pages in the app to follow, condense, approve and reject an ingestion
- [x] Calculate the embedding of each concept from "title: description"
- [x] Generate icons for subjects, themes and concepts
- [x] Show the concepts as a tree
- [ ] Propose a learning order from the selected documents
- [x] Show the progress of each concept
- [ ] Show on the map that a concept with content has no source
- [ ] Find a concept in a list of all concepts
- [ ] Show the parents and children of a concept in its panel, if the tree is not sufficient
- [ ] Show which concepts were merged or removed when a draft is condensed

## Lessons

- [x] Generate a lesson for each concept, with short pages for a phone screen
- [x] Rewrite a lesson, with an instruction of the learner
- [x] Pages in the app to read a lesson, request it and rewrite it
- [x] Correct a lesson after a report of the learner
- [x] Show one illustration on each page: image, diagram or equation
- [x] Decide on the format of the diagram source text: [SVG](docs/adr/0014-drawings.md)
- [x] Generate the diagrams of the lesson pages
- [ ] Videos as illustrations
- [x] Link the concepts that a lesson mentions
- [x] Show the source pages of each lesson page, with the text or image highlighted

## Exercises

- [x] Generate five exercises for each concept: multiple-choice and open questions
- [x] [Python sandbox](docs/adr/0019-script-sandbox.md) for the scripts of the exercises
- [x] [Variants](docs/adr/0022-exercise-variants.md) from a script, for numerical or symbolic (sympy) questions and answers
- [x] Variants that an LLM writes, for all other exercises
- [ ] LLM mode
- [x] [Numbers and formulas](docs/adr/0023-number-and-formula-answers.md) as answers, typed or drawn, with an exact check
- [ ] No-LLM mode, with multiple-choice questions, numbers and formulas only: fixed, from a script, or the computed question of a prompt recipe
- [x] "I don't know" answer for all exercises
- [x] Confidence slider, with 100% as the default
- [x] Exercise page with one question at a time, repeats at the end, and results
- [x] Drawings and handwritten equations as answers to open questions, read by a multimodal LLM
- [x] Correct an exercise after a report of the learner
- [ ] First quiz, to find what the learner knows
- [ ] Partial score for multiple-choice questions with several correct choices

## Learning

- [x] Spaced repetition: completed concepts come back often at first, then less often
- [x] Calculate the next date from the date, score and confidence of the completions
- [x] Decide when a concept is complete

## Application

- [x] Pages for the subjects and their references
- [x] Change and delete a subject
- [x] Phone interface
- [x] [Animations](docs/adr/0021-motion.md) of pages, interactions and results
- [x] Deployment with `make deploy`, on one address for the app and the API
- [ ] Teacher and student users
