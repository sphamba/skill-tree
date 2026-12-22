import pytest

from api.models.exercise import OpenQuestion
from api.models.ingestion import (
    Draft,
    DraftConcept,
    DraftExercise,
    DraftReference,
    FoundConcept,
    PageResult,
)
from api.services.orchestrator import (
    ConceptMerge,
    ConceptUpdate,
    ExerciseLink,
    NewConcept,
    PageChanges,
    Revision,
    ThemeTitle,
    Tree,
    apply_page,
    apply_revision,
)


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
    empty = Revision(themes=[], updates=[], merges=[], removed=[])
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
            themes=[ThemeTitle(key="nt1", title="Renamed")],
            merges=[ConceptMerge(into="nc1", merged=["nc2"])],
        ),
        max_concepts=2,
    )
    assert draft.themes == {"nt1": "Renamed"}
    assert list(draft.concepts) == ["nc1", "nc3"]
    assert draft.concepts["nc1"].requires == ("c2",)
    assert draft.concepts["nc1"].references == (reference(1), reference(2))
    assert draft.concepts["nc1"].from_sources
    assert draft.concepts["nc3"].requires == ("nc1",)
    assert draft.exercises[0].concept == "nc1"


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
