import { expect, test } from "vitest";

import { currentIngestion, ingestionText, sourceStatus } from "@/ingestion";

type Ingestion = Parameters<typeof ingestionText>[0];

const ingestion = (changes: Partial<Ingestion> = {}): Ingestion => ({
  id: 1,
  subject_id: 1,
  source_id: 1,
  step: "reading",
  error: null,
  pages: 0,
  pages_done: 0,
  concepts: 0,
  concepts_ready: 0,
  concepts_failed: 0,
  ...changes
});

test.each([
  [{}, "Preparing the document"],
  [{ pages: 24, pages_done: 8 }, "Reading page 9 of 24"],
  [{ pages: 24, pages_done: 24 }, "Completing the draft"],
  [{ error: "No answer." }, "Paused: No answer."],
  [{ step: "review", error: "A remark" }, "A draft is ready for review"],
  [{ step: "done", error: "A remark" }, "Completed"]
] satisfies [Partial<Ingestion>, string][])("%o is '%s'", (changes, text) => {
  expect(ingestionText(ingestion(changes))).toBe(text);
});

test("the open ingestion comes before the one that writes exercises", () => {
  const exercises = ingestion({ id: 2, step: "exercises" });
  const review = ingestion({ id: 1, step: "review" });
  expect(currentIngestion([exercises, review], 1)).toBe(review);
  expect(currentIngestion([exercises], 1)).toBe(exercises);
  expect(currentIngestion([ingestion({ step: "done" })], 1)).toBeUndefined();
  expect(currentIngestion([review], 2)).toBeUndefined();
});

test("the status of a document uses the ingestions of the subject only", () => {
  const source = {
    id: 1,
    subject_ids: [1]
  } as Parameters<typeof sourceStatus>[0];
  const status = (...ingestions: Ingestion[]) =>
    sourceStatus(source, 1, ingestions);
  expect(status(ingestion())).toBe("open");
  expect(status(ingestion({ step: "rejected" }))).toBe("rejected");
  expect(
    status(ingestion({ step: "rejected" }), ingestion({ step: "done" }))
  ).toBe("included");
  expect(sourceStatus(source, 2, [ingestion()])).toBe("absent");
});
