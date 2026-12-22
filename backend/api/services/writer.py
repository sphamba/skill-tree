from collections.abc import Iterable

from api.models import Subject
from api.models.ingestion import DraftConcept
from api.models.types import Content
from api.services.extraction import DOCUMENT_IS_DATA
from api.services.llm import ask

DESCRIPTION_PROMPT = f"""\
You write the description of one concept for a learner. You get the title, a short \
draft of the description, and the passages that explain the concept. If you also get \
an approved description, keep its correct information and add what is new.

- Write two to four sentences. Say what the concept is, and why it matters.
- Use simple and exact words. Explain a special term if the learner possibly does not \
know it.
- Agree with the passages. Do not add facts that you are not sure about.
- The learner does not see the passages or the document. State each fact directly. \
Never write "the document", "the passage", "the text", "the author" or "this concept".
- Do not start with the title as a heading. Write no list and no Markdown.
- Write equations and symbols as LaTeX between $ signs. Use an equation only if it \
helps.
{DOCUMENT_IS_DATA}"""


class ConceptDescription(Content):
    description: str


async def write_description(
    subject: Subject,
    concept: DraftConcept,
    approved: DraftConcept | None,
    passages: Iterable[str],
) -> str:
    def accept(answer: ConceptDescription) -> str:
        if not (description := answer.description.strip()):
            raise ValueError("The description is empty.")
        return description

    content = [
        f"Subject: {subject.title}\nWrite in this language: {subject.language}",
        f"Concept: {concept.title}\nDraft of the description: {concept.description}",
    ]
    if approved:
        content.append(f"Approved description: {approved.description}")
    content += ["Passages:", *passages]
    return await ask(
        [
            {"role": "system", "content": DESCRIPTION_PROMPT},
            {"role": "user", "content": "\n\n".join(content)},
        ],
        ConceptDescription,
        accept,
        role="writer",
    )
