import json
from typing import Any

import pytest

from api.models import Subject
from api.models.exercise import OpenQuestion
from api.models.ingestion import (
    Draft,
    DraftConcept,
    DraftExercise,
    DraftReference,
    FoundConcept,
    PageResult,
)
from api.services import llm
from api.services.orchestrator import (
    ConceptMerge,
    ConceptUpdate,
    ExerciseLink,
    NewConcept,
    PageChanges,
    Revision,
    ThemeGroup,
    Themes,
    Tree,
    apply_page,
    apply_revision,
    apply_themes,
    arrange_themes,
    best_tree_size,
    describe_headings,
)

pytestmark = pytest.mark.anyio


def reference(page: int) -> DraftReference:
    return DraftReference(page_number=page, source_part_id=page, start=0, length=5)


def found(title: str, page: int = 1, *, explained: bool = True) -> FoundConcept:
    return FoundConcept(
        title=title,
        description="Text",
        theme="Theme",
        explained=explained,
        references=(reference(page),),
    )


def concept(
    title: str, *requires: str, page: int = 1, **values: object
) -> DraftConcept:
    return DraftConcept(
        title=title,
        description="Text",
        theme="nt1",
        from_sources=True,
        requires=requires,
        references=(reference(page),),
    ).model_copy(update=values)


def exercise(key: str) -> DraftExercise:
    return DraftExercise(
        concept=key,
        difficulty=1,
        question=OpenQuestion(text="Why?", reference_answer="Because."),
        references=(reference(1),),
    )


def new(key: str, *page_concepts: str, requires: tuple[str, ...] = ()) -> NewConcept:
    return NewConcept(
        key=key,
        title=f"Title {key}",
        description="Text",
        theme="Theme",
        page_concepts=list(page_concepts),
        requires=list(requires),
    )


def update(key: str, **values: object) -> ConceptUpdate:
    empty = ConceptUpdate(
        key=key,
        page_concepts=[],
        title=None,
        description=None,
        theme=None,
        add_requires=[],
        remove_requires=[],
    )
    return empty.model_copy(update=values)


def page_changes(**values: object) -> PageChanges:
    empty = PageChanges(
        new_concepts=[], updates=[], merges=[], exercises=[], ignored=[]
    )
    return empty.model_copy(update=values)


def revision(**values: object) -> Revision:
    empty = Revision(updates=[], merges=[], removed=[])
    return empty.model_copy(update=values)


def make_tree(**concepts: DraftConcept) -> Tree:
    """An approved tree with c2 <- c1, and a draft with the given concepts."""
    approved = {
        "c1": concept("One", theme="t1", from_sources=False, references=()),
        "c2": concept("Two", "c1", theme="t1", references=()),
    }
    themes = {"nt1": "New theme"} if concepts else {}
    draft = Draft(themes=themes, concepts=concepts, last_key=9)
    return Tree({"t1": "Old theme"}, approved, draft)


def test_page_adds_concepts_and_exercises() -> None:
    page = PageResult(
        concepts=(found("A"), found("B", explained=False), found("Noise")),
        exercises=(exercise("A"),),
    )
    draft = apply_page(
        make_tree(),
        page,
        page_changes(
            new_concepts=[new("x1", "p1", requires=("x2", "c2")), new("x2", "p2")],
            exercises=[ExerciseLink(exercise="e1", concept="x1")],
            ignored=["p3"],
        ),
    )
    first, second = draft.concepts
    assert list(draft.themes.values()) == ["Theme"]
    assert draft.concepts[first].requires == (second, "c2")
    assert draft.concepts[first].references == (reference(1),)
    assert [item.from_sources for item in draft.concepts.values()] == [True, False]
    assert [item.concept for item in draft.exercises] == [first]


def test_temporary_key_can_look_like_a_draft_key() -> None:
    page = PageResult(concepts=(found("A"), found("B")))
    draft = apply_page(
        make_tree(),
        page,
        page_changes(
            new_concepts=[new("nc12", "p1"), new("nc11", "p2", requires=("nc12",))]
        ),
    )
    first, second = draft.concepts
    assert draft.concepts[second].requires == (first,)


def test_requirement_can_be_a_page_key() -> None:
    page = PageResult(concepts=(found("A"), found("B"), found("Two")))
    draft = apply_page(
        make_tree(),
        page,
        page_changes(
            new_concepts=[new("x1", "p1", requires=("p3",)), new("x2", "p2")],
            updates=[update("c2", page_concepts=["p3"])],
            merges=[ConceptMerge(into="p1", merged=["p2"])],
        ),
    )
    assert [item.requires for item in draft.concepts.values()] == [("c2",)]


def test_page_can_change_approved_concept() -> None:
    tree = make_tree()
    draft = apply_page(
        tree,
        PageResult(concepts=(found("One", page=7),)),
        page_changes(updates=[update("c1", page_concepts=["p1"], title="Better")]),
    )
    tree.draft = draft
    assert not draft.concepts
    assert draft.edits["c1"].references == (reference(7),)
    assert tree.concepts["c1"].title == "Better"
    assert tree.concepts["c1"].from_sources
    assert tree.approved["c1"].title == "One"


def test_all_problems_are_in_one_error() -> None:
    tree = make_tree(nc1=concept("A", "c2"))
    page = PageResult(concepts=(found("B"), found("C")), exercises=(exercise("B"),))
    changes = page_changes(
        new_concepts=[new("x1", "p1", requires=("c99",))],
        updates=[
            update("c1", add_requires=["nc1"]),
            update("c2", theme="Theme", title="A"),
        ],
        merges=[ConceptMerge(into="nc1", merged=["c1"])],
        ignored=["p9"],
    )
    with pytest.raises(ValueError, match="not in the outline") as error:
        apply_page(tree, page, changes)
    for text in (
        "c99 is not in the outline",
        "cannot move",
        "cannot merge",
        "p2 is not used",
        "e1 is not used",
        "p9 is not in the page results",
        "same title",
        "make a cycle: ",
    ):
        assert text in str(error.value)
    assert not tree.draft.edits


def test_cycle_message_has_the_direction_of_the_outline() -> None:
    tree = make_tree(nc1=concept("A", "nc2"), nc2=concept("B", "nc3"), nc3=concept("C"))
    with pytest.raises(ValueError, match="cycle") as error:
        apply_revision(tree, revision(updates=[update("nc3", add_requires=["nc1"])]))
    cycle = str(error.value).partition(": ")[2].split(" requires ")
    keys = [item.split()[0] for item in cycle]
    assert set(zip(keys, keys[1:], strict=False)) == {
        ("nc1", "nc2"),
        ("nc2", "nc3"),
        ("nc3", "nc1"),
    }


def test_exercise_needs_a_concept_from_the_sources() -> None:
    page = PageResult(exercises=(exercise("One"),))
    changes = page_changes(exercises=[ExerciseLink(exercise="e1", concept="c1")])
    with pytest.raises(ValueError, match="c1 is outside"):
        apply_page(make_tree(), page, changes)


def test_merge_moves_everything() -> None:
    tree = make_tree(
        nc1=concept("A", "c2", page=1, from_sources=False),
        nc2=concept("B", "nc1", page=2),
        nc3=concept("C", "nc2", page=3),
    )
    tree.draft = tree.draft.model_copy(update={"exercises": (exercise("nc2"),)})
    draft = apply_revision(
        tree,
        revision(
            merges=[ConceptMerge(into="nc1", merged=["nc2"])],
        ),
        max_concepts=2,
    )
    assert list(draft.concepts) == ["nc1", "nc3"]
    assert draft.concepts["nc1"].requires == ("c2",)
    assert draft.concepts["nc1"].references == (reference(1), reference(2))
    assert draft.concepts["nc1"].from_sources
    assert draft.concepts["nc3"].requires == ("nc1",)
    assert draft.exercises[0].concept == "nc1"


def test_themes_get_the_new_concepts() -> None:
    concepts = {f"nc{number}": concept(f"C{number}") for number in range(1, 10)}
    tree = make_tree(**concepts)
    [approved] = tree.approved_themes

    def arrange(**groups: list[str]) -> Draft:
        themes = [ThemeGroup(title=key, concepts=keys) for key, keys in groups.items()]
        return apply_themes(tree, Themes(themes=themes))

    keys = [*concepts]
    # A theme can have any number of concepts, but not only one.
    draft = arrange(Sets=keys[2:], **{approved: keys[:2]})
    assert list(draft.themes.values()) == ["Sets"]
    assert [item.theme for item in draft.concepts.values()].count(approved) == 2
    with pytest.raises(ValueError) as error:
        arrange(Sets=[*keys[:7], "c1"], Maps=[keys[6], keys[7]])
    assert str(error.value).splitlines() == [
        "c1 is not a new concept.",
        "nc7 is in two themes.",
        "nc9 has no theme.",
        'The theme "Maps" has only 1 concepts. Join it with a related theme.',
    ]


@pytest.mark.parametrize("name", ["nt1", "[nt1]", "[nt1] New theme"])
def test_key_of_a_draft_theme_gives_its_title(name: str) -> None:
    tree = make_tree(nc1=concept("A"))
    answer = Themes(themes=[ThemeGroup(title=name, concepts=["nc1"])])
    assert [*apply_themes(tree, answer).themes.values()] == ["New theme"]


def test_unknown_theme_key_is_not_a_title() -> None:
    tree = make_tree(nc1=concept("A"))
    with pytest.raises(ValueError, match="The theme nt8 is not in the outline"):
        apply_revision(tree, revision(updates=[update("nc1", theme="nt8")]))


def test_titles_have_no_marks_of_the_outline() -> None:
    tree = make_tree(nc1=concept("A"))
    changes = update("nc1", title="[nc1] Sets (outside)", theme="[nt9] New")
    draft = apply_revision(tree, revision(updates=[ConceptUpdate(**dict(changes))]))
    assert draft.concepts["nc1"].title == "Sets"
    assert list(draft.themes.values()) == ["New"]
    known = update("nc1", title="[0, 1] interval", theme="[nt1] Any")
    draft = apply_revision(tree, revision(updates=[ConceptUpdate(**dict(known))]))
    assert draft.concepts["nc1"].title == "[0, 1] interval"
    assert draft.themes == tree.draft.themes


def test_details_ignore_merged_concepts() -> None:
    assert make_tree().details(["nc9"]) == "(none)"


def test_tree_size_follows_the_document_size() -> None:
    sizes = [best_tree_size(size) for size in (0, 6_000, 16_000, 800_000)]
    assert sizes == [1, 1, 2, 100]


def test_removal_keeps_the_path() -> None:
    tree = make_tree(nc1=concept("A", "c2"), nc2=concept("B", "nc1"))
    tree.draft = tree.draft.model_copy(update={"exercises": (exercise("nc1"),)})
    draft = apply_revision(tree, revision(removed=["nc1"]), max_concepts=1)
    assert draft.concepts["nc2"].requires == ("c2",)
    assert not draft.exercises
    with pytest.raises(ValueError, match="must be empty"):
        apply_revision(tree, revision(removed=["nc1"]))
    with pytest.raises(ValueError, match="has 2 new concepts"):
        apply_revision(tree, revision(), max_concepts=1)


def test_removal_after_a_merge() -> None:
    tree = make_tree(
        nc1=concept("A", "nc2"), nc2=concept("B", "c2"), nc3=concept("C", "nc1")
    )
    merge = ConceptMerge(into="nc2", merged=["nc1"])
    draft = apply_revision(
        tree, revision(merges=[merge], removed=["nc1"]), max_concepts=2
    )
    assert list(draft.concepts) == ["nc2", "nc3"]
    assert draft.concepts["nc3"].requires == ("nc2",)

    draft = apply_revision(
        tree, revision(merges=[merge], removed=["nc2"]), max_concepts=1
    )
    assert draft.concepts["nc3"].requires == ("c2",)


def test_requirement_must_exist() -> None:
    tree = make_tree(nc1=concept("A", "nc7"))
    with pytest.raises(ValueError, match="nc1 requires nc7, which does not exist"):
        apply_revision(tree, revision())


def test_only_unchanged_concepts_stay_written() -> None:
    tree = make_tree(
        nc1=concept("A"), nc2=concept("B"), nc3=concept("C", page=2), nc4=concept("D")
    )
    keys = ("nc1", "nc2", "nc3", "nc4")
    tree.draft = tree.draft.model_copy(update={"revised": True, "written": keys})
    draft = apply_revision(
        tree,
        revision(
            updates=[
                update("nc2", title="B", add_requires=["nc4"]),
                update("nc4", title="New"),
            ],
            merges=[ConceptMerge(into="nc1", merged=["nc3"])],
        ),
    )
    assert draft.written == ("nc2",)
    assert not draft.revised


def test_outline() -> None:
    tree = make_tree(nc1=concept("A", "c2", "c1"))
    assert tree.outline() == (
        "Theme [t1] Old theme\n[c1] One (outside)\n[c2] Two (requires: c1)\n\n"
        "Theme [nt1] New theme\n[nc1] A (requires: c2, c1)"
    )


async def test_themes_get_the_structure_of_the_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompts: list[str] = []

    async def complete(messages: list[Any], **_: object) -> str:
        prompts.append(messages[1]["content"])
        groups = [
            {"title": "Sets", "concepts": ["nc1", "nc2"]},
            {"title": "Maps", "concepts": ["nc3"]},
        ]
        return json.dumps({"themes": groups})

    monkeypatch.setattr(llm, "complete", complete)
    tree = make_tree(
        nc1=concept("A", references=(reference(12), reference(3), reference(3))),
        nc2=concept("B", "c1", references=(reference(4),)),
        nc3=concept("C", references=(reference(20),)),
    )
    pages = [
        (3, "## Chapter 1. Sets\n\nText ## no heading\n## Union"),
        (20, "## Chapter 2. Maps"),
    ]
    headings = describe_headings(pages)
    assert headings == "3: Chapter 1. Sets\n3: Union\n20: Chapter 2. Maps"
    assert describe_headings([(1, "Text")]) == "(none)"

    draft = await arrange_themes(Subject(title="S"), tree, headings)
    assert [*draft.themes.values()] == ["Sets", "Maps"]
    assert (
        "[nc1] A (pages: 3, 12)\n[nc2] B (pages: 4)\n[nc3] C (pages: 20)"
        in (prompts[0])
    )
    assert headings in prompts[0]
