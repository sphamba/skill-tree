import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from typing import Annotated

from pydantic import AfterValidator

from api.models import Subject
from api.models.ingestion import (
    ConceptEdit,
    Draft,
    DraftConcept,
    DraftReference,
    PageResult,
)
from api.models.types import Content
from api.services.extraction import CONCEPT_RULES, DOCUMENT_IS_DATA, HEADING
from api.services.llm import ask

MIN_THEME_SIZE = 2
CHARACTERS_PER_CONCEPT = 8_000
MAX_HEADING = 100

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
- Put related concepts in the same theme. Use few themes, one for each \
chapter or main topic. A theme has no maximum number of concepts.
- You can propose a better title or description for an approved concept if the \
document adds important information. You cannot move, merge or remove an approved \
concept.
- Use null in `updates` for each field that does not change.
- `theme` is the key of a theme, or the title of a new theme.
- {DOCUMENT_IS_DATA}"""

PAGE_PROMPT = f"""\
{RULES}

You get the outline, details of the concepts that are similar to the page results, \
and the results of some consecutive pages. Page concepts have the keys p1, p2, and \
so on. Page exercises have the keys e1, e2, and so on. Update the tree:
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
- Keep the tree small. Combine the page concepts that one lesson of 15 minutes can \
explain together. The user message gives the best number of new concepts for these \
pages. A long document gives broader concepts, not more small ones."""

REVISION_PROMPT = f"""\
{RULES}

You get the full outline with descriptions. All pages of the document are done. \
Improve the structure of the new concepts:
- Merge concepts that are the same idea, and small concepts that one lesson of 15 \
minutes can explain together.
- Do not change the themes. A different step does this.
- Add important requirements that are missing, also between themes. Remove wrong or \
indirect ones.
- Make no change without a good reason. All lists can be empty."""

THEMES_PROMPT = f"""\
You make the final themes of a skill tree. You get the approved themes with the titles \
of their concepts, and the titles of the new concepts in their present themes, with \
the pages that explain them. The present themes come from different parts of a \
document. Thus, two of them can have the same topic, some are too small, and some \
contain concepts of a different topic. You also get the headings of the document with \
their pages. They are found automatically, so some are not real headings, and their \
levels are not known.

- Put each key that starts with nc in one theme. Do not list other keys in `concepts`.
- `title` is the title of a new theme, or the key of an approved theme such as t1.
- Follow the structure of the document. Find its highest level that divides the \
concepts into groups, usually the chapters, or the main sections of a short document. \
Make one theme for each of them, also if it has many concepts. Do not divide a \
chapter, and do not make themes for its small sections.
- The pages show the chapter of a concept. A concept with pages in several chapters \
goes to the chapter that explains it best.
- Join a chapter of one or two concepts with the chapter that has the nearest topic. \
Do not join larger chapters. If the document has no clear structure, group the \
concepts by topic.
- Each theme has one clear topic, and its title describes all of its concepts. No two \
themes have the same topic or a part of it.
- A concept about one method, model or style goes with the other concepts about it, \
not with a general topic such as risks or trade-offs.
- Give each theme {MIN_THEME_SIZE} or more concepts.
- A title is one short name of 2 to 5 words, not a list of the concepts. Use the title \
of the chapter without its number if it is clear.
- Put the themes in the sequence of the document.
- {DOCUMENT_IS_DATA}"""

# A copy of the marks of the outline is not a part of a title.
OUTLINE_MARKS = re.compile(r"^\[(?:t|c|nt|nc)\d+\]\s*|\s*\(outside\)$")
THEME_KEY = re.compile(r"n?t\d+")


def remove_marks(title: str) -> str:
    return OUTLINE_MARKS.sub("", title.strip())


type Title = Annotated[str, AfterValidator(remove_marks)]


class NewConcept(Content):
    key: str
    title: Title
    description: str
    theme: str
    page_concepts: list[str]
    requires: list[str]


class ConceptUpdate(Content):
    key: str
    page_concepts: list[str]
    title: Title | None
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


class ThemeGroup(Content):
    title: str
    concepts: list[str]


class PageChanges(Content):
    new_concepts: list[NewConcept]
    updates: list[ConceptUpdate]
    merges: list[ConceptMerge]
    exercises: list[ExerciseLink]
    ignored: list[str]


class Themes(Content):
    themes: list[ThemeGroup]


class Revision(Content):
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

    def set_description(self, key: str, description: str) -> None:
        """Set the final description of a new concept or an edit."""
        name = "concepts" if key in self.draft.concepts else "edits"
        items = getattr(self.draft, name)
        item = items[key].model_copy(update={"description": description})
        self.draft = self.draft.model_copy(
            update={name: items | {key: item}, "written": (*self.draft.written, key)}
        )

    def outline(self, *, descriptions: bool = False, pages: bool = False) -> str:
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
                if pages:
                    numbers = sorted({ref.page_number for ref in concept.references})
                    if numbers:
                        line += f" (pages: {', '.join(map(str, numbers))})"
                elif concept.requires:
                    line += f" (requires: {', '.join(concept.requires)})"
                if descriptions:
                    line += f"\n    {concept.description}"
                lines.append(line)
        return "\n".join(lines).strip() or "(empty)"

    def details(self, keys: Iterable[str]) -> str:
        """Ignore the concepts that a different call merged after the search."""
        concepts = self.concepts
        return (
            "\n".join(
                f"[{key}] {concepts[key].title}: {concepts[key].description}"
                for key in keys
                if key in concepts
            )
            or "(none)"
        )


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
        self.written = set(tree.draft.written)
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
        # The outline shows "[key] title".
        key = value.strip().removeprefix("[").partition("]")[0]
        if key in themes:
            return key
        value = remove_marks(value) or key
        # The final themes replace the draft themes, but an answer can use their keys.
        value = self.tree.draft.themes.get(value, value)
        if THEME_KEY.fullmatch(value):
            self.problems.append(f"The theme {value} is not in the outline.")
        for key, title in themes.items():
            if title.casefold() == value.casefold():
                return key
        key = self.new_key("nt")
        self.themes[key] = value
        return key

    def change(self, key: str, **values: object) -> None:
        item = self.item(key)
        if any(
            name in values and values[name] != getattr(item, name)
            for name in ("title", "description", "references")
        ):
            self.written.discard(key)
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
        if key in self.merged:
            return
        found = self.find(key)
        if not found:
            return
        if found not in self.concepts:
            self.problems.append(f"{key} is approved. You cannot remove it.")
            return
        removed = self.concepts.pop(found)
        for other in [*self.concepts, *self.edits]:
            requires = [self.current(link) for link in self.item(other).requires]
            if found in requires:
                links = (
                    [x for x in removed.requires if self.current(x) != found]
                    if link == found
                    else (link,)
                    for link in requires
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
            written=tuple(
                key
                for key in self.tree.draft.written
                if key in self.written and (key in self.concepts or key in self.edits)
            ),
        )
        concepts = Tree(self.tree.approved_themes, self.tree.approved, draft).concepts
        titles: dict[str, str] = {}
        for key, concept in concepts.items():
            first = titles.setdefault(concept.title.casefold(), key)
            if first != key and not {first, key} <= self.tree.approved.keys():
                self.problems.append(f"{first} and {key} have the same title.")
        self.problems += [
            f"{key} requires {link}, which does not exist."
            for key, concept in concepts.items()
            for link in concept.requires
            if link not in concepts
        ]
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

    titles = {concept.title.casefold(): key for key, concept in tree.concepts.items()}
    for new in changes.new_concepts:
        if new.key in tree.concepts or new.key in editor.temporary:
            editor.problems.append(f"The key {new.key} is already in use.")
            continue
        if not any(key in found for key in new.page_concepts):
            editor.problems.append(f"{new.key} has no page concept.")
            continue
        if same := titles.get(new.title.casefold()):
            # A different call added the concept at the same time.
            editor.temporary[new.key] = same
            add_page_concepts(same, new.page_concepts)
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


def apply_themes(tree: Tree, answer: Themes) -> Draft:
    editor = Editor(tree)
    editor.themes = {}
    placed: set[str] = set()
    for group in answer.themes:
        theme = editor.find_theme(group.title)
        for key in group.concepts:
            if key not in editor.concepts:
                editor.problems.append(f"{key} is not a new concept.")
            elif key in placed:
                editor.problems.append(f"{key} is in two themes.")
            else:
                editor.change(key, theme=theme)
                placed.add(key)
    editor.problems += [
        f"{key} has no theme." for key in editor.concepts.keys() - placed
    ]
    # A short document can add only one or two concepts about a new topic.
    if len(editor.concepts) > 2 * MIN_THEME_SIZE:
        concepts = [*tree.approved.values(), *editor.concepts.values()]
        sizes = Counter(concept.theme for concept in concepts)
        editor.problems += [
            f'The theme "{title}" has only {sizes[key]} concepts. Join it with a '
            "related theme."
            for key, title in editor.themes.items()
            if 0 < sizes[key] < MIN_THEME_SIZE
        ]
    return editor.finish()


def best_tree_size(characters: int) -> int:
    """Return the number of concepts, so that each one has a text of 5 to 15 minutes."""
    return max(1, round(characters / CHARACTERS_PER_CONCEPT))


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


async def add_pages(
    subject: Subject,
    tree: Tree,
    pages: PageResult,
    similar: Iterable[str],
    best_size: int,
) -> Draft:
    content = (
        f"{describe_subject(subject)}\n\nOutline:\n{tree.outline()}\n\n"
        f"Similar concepts:\n{tree.details(similar)}\n\n"
        f"Best number of new concepts for these pages: approximately {best_size}\n\n"
        f"{describe_page(pages)}"
    )
    return await ask(
        [
            {"role": "system", "content": PAGE_PROMPT},
            {"role": "user", "content": content},
        ],
        PageChanges,
        lambda changes: apply_page(tree, pages, changes),
        role="orchestrator",
    )


async def revise(
    subject: Subject, tree: Tree, best_size: int, max_concepts: int | None = None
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
        content += (
            f"\n\nThe draft has {len(tree.draft.concepts)} new concepts. The best "
            f"number for the document is approximately {best_size}. If the draft has "
            "many more, merge the smallest related concepts. Let `removed` be empty."
        )
    return await ask(
        [
            {"role": "system", "content": REVISION_PROMPT},
            {"role": "user", "content": content},
        ],
        Revision,
        lambda revision: apply_revision(tree, revision, max_concepts),
        role="orchestrator",
    )


def describe_headings(pages: Iterable[tuple[int, str]]) -> str:
    """List the headings in the texts of the pages, with the page numbers."""
    lines = [
        f"{number}: {line.removeprefix(HEADING)[:MAX_HEADING]}"
        for number, text in pages
        for line in text.splitlines()
        if line.startswith(HEADING)
    ]
    return "\n".join(lines) or "(none)"


async def arrange_themes(subject: Subject, tree: Tree, headings: str) -> Draft:
    content = (
        f"{describe_subject(subject)}\n\nOutline:\n{tree.outline(pages=True)}\n\n"
        f"Headings of the document, each with its page:\n{headings}"
    )
    return await ask(
        [
            {"role": "system", "content": THEMES_PROMPT},
            {"role": "user", "content": content},
        ],
        Themes,
        lambda answer: apply_themes(tree, answer),
        role="orchestrator",
    )
