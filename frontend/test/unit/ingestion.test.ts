import { expect, test } from "vitest";

import {
  conceptsInWork,
  conceptText,
  currentIngestion,
  ingestionStage,
  ingestionText,
  sourceStatus
} from "@/ingestion";

type Ingestion = Parameters<typeof ingestionText>[0];

const ingestion = (changes: Partial<Ingestion> = {}): Ingestion => ({
  id: 1,
  subject_id: 1,
  source_id: 1,
  step: "reading",
  error: null,
  pages: 0,
  pages_done: 0,
  pages_failed: 0,
  concepts: 0,
  concepts_ready: 0,
  concepts_failed: 0,
  ...changes
});

test.each([
  [{}, "Preparing the document"],
  [{ pages: 24, pages_done: 8 }, "Reading page 9 of 24"],
  [{ pages: 24, pages_done: 8, pages_failed: 2 }, "Reading page 11 of 24"],
  [{ pages: 24, pages_done: 22, pages_failed: 2 }, "Completing the draft"],
  [{ error: "No answer." }, "Paused: No answer."],
  [
    { step: "exercises", concepts: 150, concepts_ready: 12 },
    "Writing lessons: 12 of 150 concepts"
  ],
  [{ step: "review", error: "A remark" }, "A draft is ready for review"],
  [{ step: "done", error: "A remark" }, "Completed"]
] satisfies [Partial<Ingestion>, string][])("%o is '%s'", (changes, text) => {
  expect(ingestionText(ingestion(changes))).toBe(text);
});

test("the progress is unknown until the first page is in the draft", () => {
  const stage = (changes: Partial<Ingestion>) =>
    ingestionStage(ingestion(changes));
  expect(stage({}).title).toBe("The app prepares the document");
  expect(stage({ pages: 24 }).value).toBeUndefined();
  expect(stage({ pages: 24, pages_done: 5, pages_failed: 1 }).value).toBe(0.25);
  const complete = stage({ pages: 24, pages_done: 23, pages_failed: 1 });
  expect(complete.title).toBe("The app completes the draft");
  expect(complete.value).toBeUndefined();
  expect(stage({ step: "exercises" }).value).toBeUndefined();
  expect(
    stage({ step: "exercises", concepts: 4, concepts_ready: 1 }).value
  ).toBe(0.25);
});

test("the preparation shows its activity and the number of finished pages", () => {
  const stage = (
    activity: "queued" | "converting" | "formulas" | "saving",
    pages: string
  ) => {
    const { text, value } = ingestionStage(ingestion(), { activity, pages });
    return [text, value];
  };
  expect(stage("queued", "")[0]).toContain("a different document");
  expect(stage("converting", "")[0]).toContain("is not known yet");
  expect(stage("converting", "wwww")[1]).toBeUndefined();
  expect(stage("converting", "wcwc")).toEqual([
    "It finds the text and images. Pages: 2 of 4",
    0.5
  ]);
  expect(stage("formulas", "pccf")[1]).toBe(0.5);
  expect(stage("saving", "pppf")[1]).toBeUndefined();
});

test("the icons come after the last concept, also if a concept failed", () => {
  const stage = (concepts_ready: number, concepts_failed: number) =>
    ingestionStage(
      ingestion({
        step: "exercises",
        concepts: 4,
        concepts_ready,
        concepts_failed
      })
    );
  expect(stage(2, 1).title).toBe("The app writes the lessons and exercises");
  expect(stage(3, 1).title).toBe("The app draws the icons");
  expect(stage(3, 1).value).toBeUndefined();
});

test("a concept in work keeps its line, and a new one gets a free line", () => {
  type Concept = Parameters<typeof conceptText>[0];
  const themes = (...states: Concept["state"][]) => [
    {
      id: 1,
      title: "Theme",
      concepts: states.map((state, id) => ({
        id,
        title: `${id}`,
        state,
        diagrams: 6,
        diagrams_done: 2
      }))
    }
  ];
  const text = (lines: (Concept | undefined)[]) =>
    lines.map(concept => concept && `${concept.id} ${conceptText(concept)}`);

  let lines = conceptsInWork(
    [],
    themes("exercises", "lesson", "diagrams", "waiting", "waiting")
  );
  expect(text(lines)).toEqual([
    "0 Writes the exercises",
    "1 Writes the lesson",
    "2 Draws the diagrams: 2 of 6"
  ]);
  lines = conceptsInWork(
    lines,
    themes("ready", "failed", "diagrams", "exercises", "waiting")
  );
  expect(text(lines)).toEqual([
    "3 Writes the exercises",
    undefined,
    "2 Draws the diagrams: 2 of 6"
  ]);
  lines = conceptsInWork(
    lines,
    themes("ready", "failed", "ready", "lesson", "exercises")
  );
  expect(text(lines)).toEqual([
    "3 Writes the lesson",
    "4 Writes the exercises"
  ]);
});

test("the open ingestion comes before the one that writes lessons", () => {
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
