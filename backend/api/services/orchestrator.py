from collections.abc import Iterable
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from sqlalchemy.orm import defer
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.models import Concept, ConceptParent, ConceptPrerequisite, Subject, Theme
from api.models.ingestion import (
    ConceptEdit,
    Draft,
    DraftConcept,
    DraftReference,
    PageResult,
)
from api.models.types import Content
from api.services.extraction import CONCEPT_RULES, DOCUMENT_IS_DATA
from api.services.llm import ask

RULES = f"""\
You maintain a skill tree of one subject. It has themes, and each theme has concepts. \
A concept requires the concepts that a learner must know directly before it.

In the outline, each concept has the form `[key] title (requires: keys)`. Keys that \
start with t or c are approved. Keys that start with nt or nc are new in this draft. \
"(outside)" marks a concept that the sources mention but do not explain.

- {CONCEPT_RULES}
- Each idea is in the tree only one time, also if the titles are different.
- Add only direct requirements. If A requires B, and B requires C, do not add that A \
requires C.
- A requirement is something that the learner must study BEFORE the concept. A basic, \
general or older idea never requires the new or special idea that is built on it.
- Requirements must not make a cycle. Many paths can go to the same concept.
- Put related concepts in the same theme. Use few themes, with approximately 3 to 12 \
concepts in each.
- You can propose a better title or description for an approved concept if the \
document adds important information. You cannot move, merge or remove an approved \
concept.
- Use null in `updates` for each field that does not change.
- `theme` is the key of a theme, or the title of a new theme.
- {DOCUMENT_IS_DATA}"""

PAGE_PROMPT = f"""\
{RULES}

You get the outline, details of the concepts that are similar to the page results, \
and the results of one page. Page concepts have the keys p1, p2, and so on. Page \
exercises have the keys e1, e2, and so on. Update the tree:
- If a page concept is already in the tree, add its key to `page_concepts` in \
`updates`. The `key` of an update is a key of the outline, never a page key. The code \
then adds its references.
- If it is a detail, an example, a special case, or a part of a concept in the tree, \
also add its key to `page_concepts` of that concept, and improve the description if \
necessary.
- If it needs its own lesson, add it to `new_concepts`. Select a temporary key such \
as x1, which you can use in `requires`. One new concept can combine several page \
concepts.
- If it is not useful for a learner of this subject, put its key in `ignored`.
- Put each page exercise in `exercises` with the concept that it trains, or in \
`ignored`. The concept must not be "(outside)".
- If a new concept is a basis for concepts that are already in the tree, add it to \
their `add_requires`.
- Use each page key at least one time.
- Keep the tree small. On average, a page gives a maximum of one new concept, and \
many pages give none."""

REVISION_PROMPT = f"""\
{RULES}

You get the full outline with descriptions. All pages of the document are done. \
Improve the structure of the new concepts:
- Merge concepts that are the same idea, and small concepts that one lesson of 15 \
minutes can explain together.
- Correct the themes. Use `themes` to give a new theme a better title.
- Add important requirements that are missing, also between themes. Remove wrong or \
indirect ones.
- Make no change without a good reason. All lists can be empty."""


class NewConcept(Content):
    key: str
    title: str
    description: str
    theme: str
    page_concepts: list[str]
    requires: list[str]


class ConceptUpdate(Content):
    key: str
    page_concepts: list[str]
    title: str | None
    description: str | None
    theme: str | None
    add_requires: list[str]
    remove_requires: list[str]


class ConceptMerge(Content):
    into: str
    merged: list[str]


class ExerciseLink(Content):
    exercise: str
    concept: str


class ThemeTitle(Content):
    key: str
    title: str


class PageChanges(Content):
    new_concepts: list[NewConcept]
    updates: list[ConceptUpdate]
    merges: list[ConceptMerge]
    exercises: list[ExerciseLink]
    ignored: list[str]


class Revision(Content):
    themes: list[ThemeTitle]
    updates: list[ConceptUpdate]
    merges: list[ConceptMerge]
    removed: list[str]


def unique[T](*groups: Iterable[T]) -> tuple[T, ...]:
    return tuple(dict.fromkeys(item for group in groups for item in group))


@dataclass
class Tree:
    """The approved themes and concepts of a subject, and the draft."""

    approved_themes: dict[str, str]
    approved: dict[str, DraftConcept]
    draft: Draft

    @property
    def themes(self) -> dict[str, str]:
        return self.approved_themes | self.draft.themes

    @property
    def concepts(self) -> dict[str, DraftConcept]:
        concepts = self.approved | self.draft.concepts
        for key, edit in self.draft.edits.items():
            concept = self.approved[key]
            concepts[key] = concept.model_copy(
                update={
                    "title": edit.title or concept.title,
                    "description": edit.description or concept.description,
                    "from_sources": concept.from_sources or edit.from_sources,
                    "requires": unique(concept.requires, edit.requires),
                    "references": edit.references,
                }
            )
        return concepts

    def outline(self, *, descriptions: bool = False) -> str:
        concepts = self.concepts
        lines = []
        for theme_key, title in self.themes.items():
            lines.append(f"\nTheme [{theme_key}] {title}")
            for key, concept in concepts.items():
                if concept.theme != theme_key:
                    continue
                line = f"[{key}] {concept.title}"
                if not concept.from_sources:
                    line += " (outside)"
                if concept.requires:
                    line += f" (requires: {', '.join(concept.requires)})"
                if descriptions:
                    line += f"\n    {concept.description}"
                lines.append(line)
        return "\n".join(lines).strip() or "(empty)"

    def details(self, keys: Iterable[str]) -> str:
        concepts = self.concepts
        return (
            "\n".join(
                f"[{key}] {concepts[key].title}: {concepts[key].description}"
                for key in keys
            )
            or "(none)"
        )


async def load_tree(session: AsyncSession, subject_id: int, draft: Draft) -> Tree:
    themes = await session.exec(
        select(Theme)
        .where(Theme.subject_id == subject_id)
        .order_by(col(Theme.position), col(Theme.id))
    )
    approved_themes = {f"t{theme.id}": theme.title for theme in themes}
    in_subject = (
        select(Concept.id).join(Theme).where(Theme.subject_id == subject_id).subquery()
    )
    requires: dict[int, list[str]] = {}
    for query in (
        select(ConceptParent.concept_id, ConceptParent.parent_id).join(
            in_subject, col(ConceptParent.concept_id) == in_subject.c.id
        ),
        select(
            ConceptPrerequisite.concept_id, ConceptPrerequisite.prerequisite_id
        ).where(ConceptPrerequisite.subject_id == subject_id),
    ):
        for concept_id, required_id in await session.exec(query):
            requires.setdefault(concept_id, []).append(f"c{required_id}")
    concepts = await session.exec(
        select(Concept)
        .join(in_subject, col(Concept.id) == in_subject.c.id)
        .options(defer(Concept.embedding))  # ty: ignore[invalid-argument-type]
        .order_by(col(Concept.id))
    )
    approved = {
        f"c{concept.id}": DraftConcept(
            title=concept.title,
            description=concept.description,
            theme=f"t{concept.theme_id}",
            from_sources=concept.from_sources,
            requires=tuple(requires.get(concept.id or 0, ())),
        )
        for concept in concepts
    }
    return Tree(approved_themes, approved, draft)


class Editor:
    """Applies the changes of one answer to a copy of the draft.

    It collects all problems, so that the LLM can correct them together.
    """

    def __init__(self, tree: Tree) -> None:
        self.tree = tree
        self.themes = dict(tree.draft.themes)
        self.concepts = dict(tree.draft.concepts)
        self.edits = dict(tree.draft.edits)
        self.exercises = list(tree.draft.exercises)
        self.last_key = tree.draft.last_key
        self.temporary: dict[str, str] = {}
        self.merged: dict[str, str] = {}
        self.problems: list[str] = []

    def new_key(self, prefix: str) -> str:
        self.last_key += 1
        return f"{prefix}{self.last_key}"

    def current(self, key: str) -> str:
        while key in self.merged:
            key = self.merged[key]
        return key

    def find(self, key: str) -> str | None:
        current = self.current(self.temporary.get(key, key))
        if current in self.concepts or current in self.tree.approved:
            return current
        self.problems.append(
            f"The concept {key} is not in the outline and not in `new_concepts`."
        )
        return None

    def find_all(self, keys: Iterable[str]) -> tuple[str, ...]:
        found = [self.find(key) for key in keys]
        return unique(key for key in found if key)

    def find_theme(self, value: str) -> str:
        themes = self.tree.approved_themes | self.themes
        if value in themes:
            return value
        for key, title in themes.items():
            if title.casefold() == value.strip().casefold():
                return key
        key = self.new_key("nt")
        self.themes[key] = value
        return key

    def change(self, key: str, **values: object) -> None:
        if key in self.concepts:
            self.concepts[key] = self.concepts[key].model_copy(update=values)
        else:
            edit = self.edits.get(key, ConceptEdit())
            self.edits[key] = edit.model_copy(update=values)

    def item(self, key: str) -> DraftConcept | ConceptEdit:
        return self.concepts.get(key) or self.edits.get(key, ConceptEdit())

    def add(
        self,
        key: str,
        *,
        references: Iterable[DraftReference] = (),
        requires: Iterable[str] = (),
        from_sources: bool = False,
    ) -> None:
        item = self.item(key)
        self.change(
            key,
            references=unique(item.references, references),
            requires=unique(item.requires, requires),
            from_sources=item.from_sources or from_sources,
        )

    def update(self, update: ConceptUpdate) -> None:
        key = self.find(update.key)
        if not key:
            return
        for name in ("title", "description"):
            if value := getattr(update, name):
                self.change(key, **{name: value})
        if update.theme:
            theme = self.find_theme(update.theme)
            if key in self.concepts:
                self.change(key, theme=theme)
            elif theme != self.tree.approved[key].theme:
                self.problems.append(f"{key} is approved. You cannot move it.")
        removed = self.find_all(update.remove_requires)
        kept = tuple(link for link in self.item(key).requires if link not in removed)
        if removed or update.add_requires:
            self.change(key, requires=kept)
            self.add(key, requires=self.find_all(update.add_requires))

    def merge(self, merge: ConceptMerge) -> None:
        into = self.find(merge.into)
        if not into:
            return
        for key in self.find_all(merge.merged):
            if key == into:
                continue
            if key not in self.concepts:
                self.problems.append(f"{key} is approved. You cannot merge it.")
                continue
            concept = self.concepts.pop(key)
            self.add(
                into,
                references=concept.references,
                requires=concept.requires,
                from_sources=concept.from_sources,
            )
            self.merged[key] = into

    def remove(self, key: str) -> None:
        """The concepts that require the removed one get its requirements."""
        found = self.find(key)
        if not found:
            return
        if found not in self.concepts:
            self.problems.append(f"{key} is approved. You cannot remove it.")
            return
        removed = self.concepts.pop(found)
        for other in [*self.concepts, *self.edits]:
            requires = self.item(other).requires
            if found in requires:
                links = (
                    removed.requires if link == found else (link,) for link in requires
                )
                self.change(other, requires=unique(*links))
        self.exercises = [
            exercise
            for exercise in self.exercises
            if self.current(exercise.concept) != found
        ]

    def finish(self) -> Draft:
        for key in [*self.concepts, *self.edits]:
            approved = self.tree.approved.get(key)
            links = unique(self.current(link) for link in self.item(key).requires)
            known = {key, *(approved.requires if approved else ())}
            self.change(key, requires=tuple(x for x in links if x not in known))
        used_themes = {concept.theme for concept in self.concepts.values()}
        draft = Draft(
            themes={k: v for k, v in self.themes.items() if k in used_themes},
            concepts=self.concepts,
            edits={k: v for k, v in self.edits.items() if v != ConceptEdit()},
            exercises=tuple(
                exercise.model_copy(update={"concept": self.current(exercise.concept)})
                for exercise in self.exercises
            ),
            last_key=self.last_key,
        )
        concepts = Tree(self.tree.approved_themes, self.tree.approved, draft).concepts
        titles: dict[str, str] = {}
        for key, concept in concepts.items():
            first = titles.setdefault(concept.title.casefold(), key)
            if first != key and not {first, key} <= self.tree.approved.keys():
                self.problems.append(f"{first} and {key} have the same title.")
        for exercise in draft.exercises:
            if not concepts[exercise.concept].from_sources:
                self.problems.append(
                    f"{exercise.concept} is outside, so it cannot have an exercise."
                )
        try:
            TopologicalSorter(
                {key: concept.requires for key, concept in concepts.items()}
            ).prepare()
        except CycleError as error:
            # Each concept in the list is a requirement of the next one.
            cycle = " requires ".join(
                f"{key} ({concepts[key].title})" for key in reversed(error.args[1])
            )
            self.problems.append(f"These requirements make a cycle: {cycle}")
        if self.problems:
            raise ValueError("\n".join(unique(self.problems)))
        return draft


def apply_page(tree: Tree, page: PageResult, changes: PageChanges) -> Draft:
    editor = Editor(tree)
    found = {f"p{number}": item for number, item in enumerate(page.concepts, 1)}
    exercises = {f"e{number}": item for number, item in enumerate(page.exercises, 1)}

    def add_page_concepts(key: str, page_keys: list[str]) -> None:
        for page_key in page_keys:
            if page_key in found:
                concept = found[page_key]
                editor.add(
                    key,
                    references=concept.references,
                    from_sources=concept.explained,
                )

    for new in changes.new_concepts:
        if new.key in tree.concepts or new.key in editor.temporary:
            editor.problems.append(f"The key {new.key} is already in use.")
            continue
        if not any(key in found for key in new.page_concepts):
            editor.problems.append(f"{new.key} has no page concept.")
            continue
        key = editor.new_key("nc")
        editor.temporary[new.key] = key
        editor.concepts[key] = DraftConcept(
            title=new.title,
            description=new.description,
            theme=editor.find_theme(new.theme),
            from_sources=False,
        )
        add_page_concepts(key, new.page_concepts)
    # A page key in a requirement means the concept that contains the page concept.
    for item in (*changes.new_concepts, *changes.updates):
        for page_key in item.page_concepts:
            if page_key in found and item.key not in found:
                editor.temporary.setdefault(
                    page_key, editor.temporary.get(item.key, item.key)
                )
    for new in changes.new_concepts:
        if key := editor.find(new.key):
            editor.add(key, requires=editor.find_all(new.requires))
    for update in changes.updates:
        editor.update(update)
        if key := editor.find(update.key):
            add_page_concepts(key, update.page_concepts)
    for merge in changes.merges:
        editor.merge(merge)
    for link in changes.exercises:
        if link.exercise in exercises and (key := editor.find(link.concept)):
            exercise = exercises[link.exercise]
            editor.exercises.append(exercise.model_copy(update={"concept": key}))

    used = unique(
        *(item.page_concepts for item in (*changes.new_concepts, *changes.updates)),
        (link.exercise for link in changes.exercises),
        changes.ignored,
    )
    expected = {*found, *exercises}
    editor.problems += [f"{key} is not used." for key in sorted(expected - {*used})]
    editor.problems += [
        f"{key} is not in the page results." for key in used if key not in expected
    ]
    return editor.finish()


def apply_revision(
    tree: Tree, revision: Revision, max_concepts: int | None = None
) -> Draft:
    editor = Editor(tree)
    for theme in revision.themes:
        if theme.key in editor.themes:
            editor.themes[theme.key] = theme.title
        else:
            editor.problems.append(f"{theme.key} is not a new theme.")
    for update in revision.updates:
        editor.update(update)
    for merge in revision.merges:
        editor.merge(merge)
    if revision.removed and not max_concepts:
        editor.problems.append("`removed` must be empty.")
    for key in revision.removed:
        editor.remove(key)
    if max_concepts and len(editor.concepts) > max_concepts:
        editor.problems.append(
            f"The draft has {len(editor.concepts)} new concepts after your changes. "
            f"The maximum is {max_concepts}."
        )
    return editor.finish()


def describe_subject(subject: Subject) -> str:
    return (
        f"Subject: {subject.title}. {subject.description}\n"
        f"Write in this language: {subject.language}"
    )


def describe_page(page: PageResult) -> str:
    lines = ["Page concepts:"]
    for number, concept in enumerate(page.concepts, 1):
        lines.append(
            f"[p{number}] {concept.title}: {concept.description}\n"
            f"    Theme: {concept.theme}. "
            f"{'Explained' if concept.explained else 'Only mentioned'} on this page. "
            f"Requires: {', '.join(concept.requires) or 'nothing'}"
        )
    lines.append("Page exercises:")
    for number, exercise in enumerate(page.exercises, 1):
        lines.append(
            f"[e{number}] Concept: {exercise.concept}. {exercise.question.text}"
        )
    return "\n".join(lines)


async def add_page(
    subject: Subject,
    tree: Tree,
    page: PageResult,
    similar: Iterable[str],
    progress: str,
) -> Draft:
    content = (
        f"{describe_subject(subject)}\n\nOutline:\n{tree.outline()}\n\n"
        f"Similar concepts:\n{tree.details(similar)}\n\n"
        f"{progress}. New concepts in the draft: {len(tree.draft.concepts)}\n\n"
        f"{describe_page(page)}"
    )
    return await ask(
        [
            {"role": "system", "content": PAGE_PROMPT},
            {"role": "user", "content": content},
        ],
        PageChanges,
        lambda changes: apply_page(tree, page, changes),
        orchestrator=True,
    )


async def revise(
    subject: Subject, tree: Tree, max_concepts: int | None = None
) -> Draft:
    content = (
        f"{describe_subject(subject)}\n\nOutline:\n{tree.outline(descriptions=True)}"
    )
    if max_concepts:
        content += (
            f"\n\nThe draft has {len(tree.draft.concepts)} new concepts. The learner "
            f"wants a maximum of {max_concepts}. Merge related concepts, and give the "
            "result a title and a description that include all of them. Remove only "
            "concepts of small importance."
        )
    else:
        content += "\n\nLet `removed` be empty."
    return await ask(
        [
            {"role": "system", "content": REVISION_PROMPT},
            {"role": "user", "content": content},
        ],
        Revision,
        lambda revision: apply_revision(tree, revision, max_concepts),
        orchestrator=True,
    )
