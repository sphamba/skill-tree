import { expect, test } from "vitest";

import { correctionResults } from "@/report";

import { sampleTree } from "../sample-tree";

test("only a report that the model examined gives a message", () => {
  const tree = sampleTree(3, 1);
  const change = (changes: object) => ({
    ...tree,
    concepts: tree.concepts.map((concept, index) =>
      index ? concept : { ...concept, title: "Sum", ...changes }
    )
  });
  const old = change({ correcting: true });
  const results = (changes: object) => correctionResults(old, change(changes));

  expect(results({})).toEqual([expect.stringContaining("found no error")]);
  expect(results({ prerequisite_ids: [9] })).toEqual([
    "The concept “Sum” is corrected."
  ]);
  expect(results({ correcting: true })).toEqual([]);
  expect(results({ correction_error: "No answer" })).toEqual([]);
  expect(correctionResults(undefined, old)).toEqual([]);
  expect(correctionResults(tree, change({}))).toEqual([]);
});
