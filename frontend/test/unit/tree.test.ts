import { mount } from "@vue/test-utils";
import { Quasar } from "quasar";
import { expect, test } from "vitest";
import { nextTick } from "vue";

import SkillTree from "@/components/SkillTree.vue";
import {
  measureText,
  neighborsOutside,
  progressTree,
  treeChange,
  type TreeConcept
} from "@/tree";

import { sampleTree } from "../sample-tree";

const concept = (
  id: string,
  theme: string,
  requires: string[] = [],
  status: TreeConcept["status"] = "new"
): TreeConcept => ({ id, theme, title: `Concept ${id}`, requires, status });

const themes = [
  { id: "t1", title: "Vectors" },
  { id: "t2", title: "Matrices" }
];

test("the phone shows the neighbors in other themes, in both directions", () => {
  const concepts = [
    concept("a", "t1"),
    concept("b", "t1", ["a"]),
    concept("c", "t2", ["b"]),
    concept("d", "t2", ["c", "a"])
  ];
  const ids = (theme: string) =>
    [...neighborsOutside(concepts, theme)].map(([id, { needs, opens }]) => [
      id,
      needs.map(item => item.id),
      opens.map(item => item.id)
    ]);
  expect(ids("t1")).toEqual([
    ["a", [], ["d"]],
    ["b", [], ["c"]]
  ]);
  expect(ids("t2")).toEqual([
    ["c", ["b"], []],
    ["d", ["a"], []]
  ]);
});

test("a theme counts a concept without a source only if it has exercises", () => {
  const tree = sampleTree(60, 5);
  const { themes: read, concepts } = progressTree(tree);
  const own = concepts.filter(
    ({ theme, status }) => theme === 1 && status !== "outside"
  );
  const completed = own.filter(({ status }) => status === "completed");
  expect(own.length).toBeLessThan(12);
  expect(read[0]!.note).toBe(`${completed.length} of ${own.length}`);

  const outside = tree.concepts.find(
    ({ theme_id, from_sources }) => theme_id === 1 && !from_sources
  )!;
  outside.exercises = 5;
  expect(progressTree(tree).themes[0]!.note).toBe(
    `${completed.length} of ${own.length + 1}`
  );
});

test("the last completion changes the tree, and the others are there at once", () => {
  const { concepts, ...rest } = sampleTree(5, 1);
  const treeOf = (completed: number[], passed: number[] = completed) => ({
    ...rest,
    concepts: concepts.map(item => ({
      ...item,
      from_sources: true,
      exercises: 2,
      parent_ids: { 3: [1], 4: [2], 5: [1, 2] }[item.id] ?? [],
      prerequisite_ids: [],
      completed: completed.includes(item.id),
      exercises_passed: passed.includes(item.id) ? 2 : 0
    }))
  });
  const old = treeOf([]);
  const states = (...parameters: Parameters<typeof treeChange>) => {
    const change = treeChange(...parameters);
    return (
      change && [
        change.completed,
        change.before.next,
        change.before.concepts.map(({ status }) => status[0]).join("")
      ]
    );
  };
  expect(states(old, treeOf([1]), [1])).toEqual([1, 1, "aalll"]);
  expect(states(old, treeOf([1, 2]), [2, 1])).toEqual([1, 1, "aclal"]);
  expect(states(old, treeOf([1, 2]), [1, 2, 3])).toEqual([2, 2, "caall"]);
  expect(states(old, treeOf([], [1]), [1])).toBeUndefined();
  expect(treeChange(old, treeOf([1]), [])!.before.themes[0]!.note).toBe(
    "0 of 5"
  );

  const corrected = treeOf([]);
  corrected.concepts[2]!.parent_ids = [];
  expect(states(old, corrected, [])).toEqual([undefined, 1, "aalll"]);
});

test("a long title gets more width, and a long word stays complete", () => {
  const size = { widths: [100, 200], character: 10, line: 20 };
  expect(measureText("Vector", size)).toEqual({ width: 70, height: 20 });
  expect(measureText("Matrix product", size)).toEqual({
    width: 80,
    height: 40
  });
  expect(measureText("Diagonalization", size).height).toBe(20);
  expect(measureText("one two three four five six seven", size)).toEqual({
    width: 196,
    height: 40
  });
});

test("the lines to an unlocked concept and its theme are thick", () => {
  const tree = mount(SkillTree, {
    props: {
      themes,
      concepts: [
        concept("a", "t1", [], "available"),
        concept("b", "t1", ["a"], "locked"),
        concept("c", "t2", ["b"], "locked")
      ]
    },
    global: { plugins: [Quasar] },
    attachTo: document.body
  });
  // The trunk to the first theme, and the line from its title to "a".
  expect(tree.findAll(".line-parent.line--reached")).toHaveLength(2);
  tree.unmount();
});

test("a draft without progress grows while it is on the screen", async () => {
  // The tree scrolls the content of its page.
  document.body.innerHTML = '<div class="page-content"></div>';
  const tree = mount(SkillTree, {
    props: {
      themes: themes.slice(0, 1),
      concepts: [concept("a", "t1", [], "existing")]
    },
    global: { plugins: [Quasar] },
    attachTo: ".page-content"
  });
  const button = (id: string) => tree.get(`[data-concept="${id}"]`);
  const element = button("a").element;
  expect(button("a").attributes("aria-label")).toBe(
    "Concept a. Already in the subject"
  );

  await tree.setProps({
    themes,
    concepts: [
      concept("a", "t1", [], "changed"),
      concept("b", "t1", ["a"]),
      concept("c", "t2", ["b"], "outside")
    ]
  });
  await nextTick();
  expect(button("a").element).toBe(element);
  expect(
    tree.findAll("[data-concept]").map(node => node.attributes("aria-label"))
  ).toEqual([
    "Concept a. Changed",
    "Concept b. New. Needs Concept a",
    "Concept c. Not explained in your documents. Needs Concept b"
  ]);
  expect(tree.text()).not.toContain("0/");

  await button("b").trigger("click");
  expect(tree.emitted("select")).toEqual([["b"]]);
  tree.unmount();
});
