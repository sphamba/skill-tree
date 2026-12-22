import { expect, test } from "vitest";

import {
  availableConcepts,
  conceptsToStrengthen,
  conceptStatuses,
  missingConcepts,
  nextConcept,
  subjectProgress
} from "@/learning";

type Tree = Parameters<typeof nextConcept>[0];
type Concept = Tree["concepts"][number];

const concept = (id: number, changes: Partial<Concept> = {}) =>
  ({
    id,
    theme_id: 1,
    title: `Concept ${id}`,
    from_sources: true,
    exercises: 0,
    completed: false,
    parent_ids: [],
    prerequisite_ids: [],
    ...changes
  }) as unknown as Concept;

const tree = (...concepts: Concept[]) =>
  ({ themes: [{ id: 2 }, { id: 1 }], concepts }) as unknown as Tree;

const available = (...concepts: Concept[]) =>
  availableConcepts(tree(...concepts)).map(({ id }) => id);

test("a concept needs its parents and its prerequisites from other themes", () => {
  expect(
    available(
      concept(1, { completed: true }),
      concept(2, { parent_ids: [1] }),
      concept(3, { parent_ids: [1, 2] }),
      concept(4, { theme_id: 2, prerequisite_ids: [2] }),
      concept(5, { theme_id: 2, prerequisite_ids: [1] })
    )
  ).toEqual([5, 2]);
});

test("a concept outside the sources is not proposed and does not block", () => {
  expect(
    available(
      concept(1, { from_sources: false }),
      concept(2, { parent_ids: [1] })
    )
  ).toEqual([2]);
});

test("a concept outside the sources with exercises is normal, but does not block", () => {
  const written = { from_sources: false, exercises: 5 };
  const all = tree(
    concept(1),
    concept(2, { ...written, theme_id: 2 }),
    concept(3, { ...written, parent_ids: [1] }),
    concept(4, { ...written, completed: true }),
    concept(5, { theme_id: 2, prerequisite_ids: [2, 4] })
  );
  expect([...conceptStatuses(all)]).toEqual([
    [1, "available"],
    [2, "available"],
    [3, "locked"],
    [4, "completed"],
    [5, "available"]
  ]);
  expect(nextConcept(all)?.id).toBe(2);
  expect(missingConcepts(all, all.concepts[4]!)).toEqual([]);
});

test("the missing concepts are from the sources and not completed", () => {
  const last = concept(5, { parent_ids: [1, 2, 3], prerequisite_ids: [4] });
  const all = tree(
    concept(1, { completed: true }),
    concept(2),
    concept(3, { from_sources: false }),
    concept(4, { theme_id: 2 }),
    last
  );
  expect(missingConcepts(all, last).map(({ id }) => id)).toEqual([2, 4]);
});

test("a completed requirement shows that the learner knows what it needs", () => {
  const all = tree(
    concept(1),
    concept(2, { parent_ids: [1] }),
    concept(3, { theme_id: 2, prerequisite_ids: [2], completed: true }),
    concept(4, { parent_ids: [2], prerequisite_ids: [3] }),
    concept(5, { parent_ids: [1], prerequisite_ids: [3] }),
    concept(6, { parent_ids: [2] }),
    concept(7, { parent_ids: [4], prerequisite_ids: [3] })
  );
  expect([...conceptStatuses(all)]).toEqual([
    [1, "available"],
    [2, "locked"],
    [3, "completed"],
    [4, "available"],
    [5, "available"],
    [6, "locked"],
    [7, "locked"]
  ]);
  const missing = all.concepts.map(item =>
    missingConcepts(all, item).map(({ id }) => id)
  );
  expect(missing).toEqual([[], [1], [2], [], [], [2], [4]]);
});

test("each concept has a status", () => {
  const all = tree(
    concept(1, { completed: true }),
    concept(2, { parent_ids: [1] }),
    concept(3, { from_sources: false }),
    concept(4, { parent_ids: [1, 3], prerequisite_ids: [2] })
  );
  expect([...conceptStatuses(all)]).toEqual([
    [1, "completed"],
    [2, "available"],
    [3, "outside"],
    [4, "locked"]
  ]);
});

test("the next concept follows the order of the themes", () => {
  expect(nextConcept(tree(concept(1), concept(2, { theme_id: 2 })))?.id).toBe(
    2
  );
  expect(nextConcept(tree(concept(1, { completed: true })))).toBeUndefined();
  expect(nextConcept(tree())).toBeUndefined();
});

test("the concepts to strengthen keep the order of the server", () => {
  const all = { ...tree(concept(1), concept(2)), to_strengthen: [2, 1] };
  expect(conceptsToStrengthen(all).map(({ id }) => id)).toEqual([2, 1]);
});

test("the progress of a subject is the sum of its themes", () => {
  const themes = [
    { concepts: 6, concepts_completed: 3 },
    { concepts: 2, concepts_completed: 1 }
  ] as Parameters<typeof subjectProgress>[0]["themes"];
  expect(subjectProgress({ themes })).toEqual({
    concepts: 8,
    completed: 4,
    ratio: 0.5
  });
  expect(subjectProgress({ themes: [] }).ratio).toBe(0);
});
