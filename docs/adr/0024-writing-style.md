# 0024: Writing style and glossary

## Context

An LLM writes the texts for the learner in many separate calls. Without a common rule, the sentences are long, and two calls use different words for the same concept.

## Decision

### Style

- The LLM writes in ASD-STE100 Simplified Technical English. For a subject in a different language, it applies the same principles in that language. The technical terms of the subject are permitted.
- `STYLE` in `api/services/extraction.py` contains the rule. All prompts that write text for the learner use it: the page calls, the concepts of the orchestrator, descriptions, lessons, exercises, scripts, variants, corrections and the feedback of the scorer.
- The prompts that only copy or draw do not have the rule. The titles of the themes also do not have it, because they are short names.
- The code does not examine the style.

### Glossary

- The glossary contains all concepts of the subject, as `[key] title: short description`. The LLM must use these terms, and no synonyms.
- The short description is the first sentence of the description, with a maximum of 200 characters. Thus, the first sentence of a description must define the concept and be clear alone. This needs no additional LLM call and no column.
- The calls for lessons, exercises, scripts, variants and corrections get the approved concepts. The calls for descriptions get the draft, with the approved concepts.
- The keys are also the keys for the [links in a lesson](0017-lessons.md).
- The page calls and the orchestrator have no glossary, because the tree is not complete. The scorer has none, because it must be fast, and the question and the reference answer contain the correct terms.
- The glossary is at the start of the user message, before all text about one concept, and its order is fixed. Thus, the calls of one type have the same start, and a service with a prefix cache reads it only one time.

## Consequences

- Each call for a lesson, exercises, a script, a variant or a description has more input tokens: approximately 33 for each concept of the subject. This is 300 tokens for 9 concepts, and approximately 3,600 for 107. The largest possible value for 107 concepts is approximately 6,000.
- A concept and its required concepts have their first sentence two times in a call, because the glossary must be the same for all concepts.
- A new concept or a changed description changes the glossary. Texts from before the change stay as they are.
