import { themeColor } from "@/colors";
import { expect, test } from "vitest";

import type { Schemas } from "@/api/client";
import {
  changedParts,
  draftChanges,
  draftConcept,
  draftReferences,
  draftTree
} from "@/draft";
import { mergeByPage, passageBoxes } from "@/references";

import { sampleTree } from "../sample-tree";

const passage = (page_number: number, start = 0) => ({
  page_number,
  source_part_id: page_number,
  start,
  length: 10
});

const node = (
  id: number,
  title: string,
  changes: Partial<Schemas["ConceptNode"]> = {}
): Schemas["ConceptNode"] => ({
  ...sampleTree(1, 1).concepts[0]!,
  id,
  title,
  description: `Present text of ${title}`,
  from_sources: true,
  ...changes
});

const tree: Schemas["SubjectTree"] = {
  themes: [{ id: 1, title: "Vectors", icon: "<svg/>" }],
  to_strengthen: [],
  concepts: [
    node(1, "Vector"),
    node(2, "Dot product", { parent_ids: [1] }),
    node(3, "Cross product", { from_sources: false, prerequisite_ids: [2] })
  ]
};

const details = {
  draft: {
    themes: { nt1: "Matrices" },
    concepts: {
      nc1: {
        title: "Projection",
        description: "New text",
        theme: "t1",
        from_sources: true,
        requires: ["c2"],
        references: [passage(1), passage(1, 20), passage(2)]
      },
      nc2: {
        title: "Tensor",
        description: "A mention",
        theme: "nt1",
        from_sources: false,
        requires: ["nc1"],
        references: [passage(3)]
      }
    },
    edits: {
      c2: {
        title: "Inner product",
        description: "Draft text",
        from_sources: false,
        requires: ["c1", "nc1"],
        references: [passage(2)]
      }
    },
    exercises: [
      {
        concept: "nc1",
        difficulty: 2,
        question: {
          answer_type: "open",
          text: "Calculate it.",
          reference_answer: "1"
        },
        references: [passage(4)]
      }
    ],
    last_key: 2,
    revised: true,
    written: []
  },
  approved: {
    c2: {
      title: "Dot product",
      description: "Present text of Dot product",
      theme: "t1",
      from_sources: true,
      requires: ["c1"],
      references: []
    }
  }
} as unknown as Schemas["IngestionDetails"];

const view = draftTree(tree, details);

test("the draft tree joins the subject and the draft", () => {
  expect(view.themes).toEqual([
    { id: "t1", title: "Vectors", icon: "<svg/>", note: "1 new" },
    { id: "nt1", title: "Matrices", note: "New" }
  ]);
  expect(
    view.concepts.map(({ id, title, theme, requires, status }) => [
      id,
      title,
      theme,
      requires,
      status
    ])
  ).toEqual([
    ["c1", "Vector", "t1", [], "existing"],
    ["c2", "Inner product", "t1", ["c1", "nc1"], "changed"],
    ["c3", "Cross product", "t1", ["c2"], "outside"],
    ["nc1", "Projection", "t1", ["c2"], "new"],
    ["nc2", "Tensor", "nt1", ["nc1"], "outside"]
  ]);
});

test("the lists contain only what the draft adds or changes", () => {
  const { changed, new: added, mentioned } = draftChanges(view, details);
  const texts = (items: typeof changed) =>
    items.map(({ concept, caption }) => [concept.id, caption]);
  expect(texts(changed)).toEqual([
    ["c2", "Title, description, requirements, sources"]
  ]);
  expect(texts(added)).toEqual([
    ["nc1", "Vectors. 1 exercise from the document"]
  ]);
  expect(texts(mentioned)).toEqual([["nc2", "Matrices"]]);
});

test("an edit that adds only a source has no text to compare", () => {
  const edit = {
    title: null,
    description: "Present text of Dot product",
    from_sources: false,
    requires: ["c1"],
    references: [passage(2)]
  };
  const draft = { ...details.draft, edits: { c2: edit } };
  const parts = changedParts({ ...details, draft }, "c2");
  expect(Object.entries(parts).filter(([, changed]) => changed)).toEqual([
    ["sources", true]
  ]);
});

test("the panel of a changed concept has the present and the new text", () => {
  const panel = draftConcept(view, tree, details, "c2")!;
  expect(panel).toMatchObject({
    theme: "Vectors",
    color: themeColor(0),
    description: "Draft text",
    before: {
      title: "Dot product",
      description: "Present text of Dot product"
    },
    presentId: 2
  });
  expect(
    panel.requires.map(({ concept, isNew }) => [concept.id, isNew])
  ).toEqual([
    ["c1", false],
    ["nc1", true]
  ]);
  const added = draftConcept(view, tree, details, "nc1")!;
  expect(added.before).toEqual({});
  expect(added.exercises).toHaveLength(1);
  expect(added.presentId).toBeUndefined();
  expect(draftConcept(view, tree, details, "nc9")).toBeUndefined();
});

test("the passages of a page are one source, with all their boxes", () => {
  const { references } = details.draft.concepts.nc1!;
  const pages = mergeByPage(
    draftReferences(references, { id: 5, title: "Notes" })
  );
  expect(pages.map(page => page.page_number)).toEqual([1, 2]);

  const box = (left: number) => ({ left, top: 0, right: 1, bottom: 1 });
  const page = {
    text_boxes: [
      { start: 0, end: 10, box: box(0.1) },
      { start: 10, end: 20, box: box(0.2) },
      { start: 20, end: 40, box: box(0.3) }
    ],
    pictures: [
      { id: 7, box: box(0.4), caption: null },
      { id: 8, box: box(0.5), caption: null }
    ]
  } as unknown as Schemas["SourcePage"];
  expect(
    passageBoxes(page, [
      ...pages[0]!.passages!,
      { page_number: 1, source_image_id: 8 }
    ])
  ).toEqual([box(0.1), box(0.3), box(0.5)]);
});
