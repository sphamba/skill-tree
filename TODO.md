# TODO

The app generates custom lessons and exercises from the documents of the user, for example PDF files. The lessons and exercises are built around a skill tree of concepts. Learners follow the tree, do the exercises, and repeat them at increasing intervals.

## Database

- [x] Schema for subjects, sources, themes, concepts, lessons, exercises, references and completions
- [ ] Vector index on the embeddings when a table is large
- [ ] Check in a service that each concept has at least one source reference
- [x] Reject cycles in the concept graph
- [x] Delete the older drawings of an exercise
- [ ] Delete the files of deleted rows

## Sources

- [x] Drop documents (PDF and images) in the app
- [x] Install docling
- [x] Ingest documents with docling: page image, text, text boxes, embedding
- [ ] Extract diagrams, images and equations from the documents
- [ ] Find sources on the web, or generate content with an LLM
- [ ] Video and audio sources, with extraction of videos for lessons

## Skill tree

- [x] Generate themes and concepts from a source, with a draft that the user approves
- [x] Generate the parent concepts and the prerequisites from other themes
- [ ] Generate the lesson and exercises of a concept that the sources mention but do not explain, when the user asks for it. The concept keeps the mark that no source explains it.
- [ ] Pages in the app to follow, condense, approve and reject an ingestion
- [x] Calculate the embedding of each concept from "title: description"
- [x] Generate icons for subjects, themes and concepts
- [ ] Show the concepts as a graph or tree
- [ ] Decide on the display: a path (as in Duolingo), a skill tree, or both
- [ ] Propose a learning order from the selected documents
- [ ] Show the skill level of each concept
- [ ] Find a concept in a list of all concepts
- [ ] Show the parents and children of a concept in its panel, if the tree is not sufficient
- [ ] Show which concepts were merged or removed when a draft is condensed

## Lessons

- [ ] Generate a lesson for each concept, with short pages for a phone screen
- [ ] Show one illustration on each page: image, diagram, equation or video
- [x] Decide on the format of the diagram source text: [SVG](docs/adr/0014-drawings.md)
- [ ] Generate the diagrams of the lesson pages
- [ ] Link each concept that a text mentions
- [ ] Show the source pages for each piece of information, with the text or image highlighted

## Exercises

- [x] Generate five exercises for each concept: multiple-choice and open questions
- [ ] Python sandbox for script recipes. It must exist before the first script runs.
- [ ] Script recipes that change numerical or symbolic (sympy) questions and answers
- [ ] Prompt recipes that make an LLM generate the question and answers
- [ ] LLM mode
- [ ] No-LLM mode, with multiple-choice questions only: fixed, from a script, or the computed question of a prompt recipe
- [x] "I don't know" answer for all exercises
- [x] Confidence slider, with 100% as the default
- [x] Exercise page with one question at a time, repeats at the end, and results
- [x] Drawings and handwritten equations as answers to open questions, read by a multimodal LLM
- [ ] First quiz, to find what the learner knows
- [ ] Partial score for multiple-choice questions with several correct choices

## Learning

- [ ] Spaced repetition: frequent reviews at first, then less frequent
- [ ] Calculate the next review from the date, score and confidence of the completions
- [x] Decide when a concept is complete

## Application

- [x] Pages for the subjects and their references
- [ ] Change and delete a subject
- [ ] Phone interface
- [ ] Teacher and student users
