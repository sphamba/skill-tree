import { expect, test } from "vitest";

import {
  confidenceText,
  exerciseState,
  recordScore,
  sessionResults,
  startSession,
  verdict,
  type Session
} from "@/session";

type Exercise = Session["exercises"][number];
type Solution = Parameters<typeof verdict>[0]["solution"];

const exercise = (id: number, last_score: number | null = null) =>
  ({ id, last_score }) as Exercise;
const ids = (exercises: Exercise[]) => exercises.map(({ id }) => id);

test("a session has the exercises that are not passed", () => {
  const { exercises, queue } = startSession([
    exercise(1, 0.8),
    exercise(2, 0.79),
    exercise(3)
  ]);
  expect(ids(exercises)).toEqual([2, 3]);
  expect(ids(queue)).toEqual([2, 3]);
});

test("a session has all exercises if all are passed", () => {
  const all = [exercise(1, 1), exercise(2, 0.8)];
  expect(startSession(all).queue).toEqual(all);
  expect(startSession([]).queue).toEqual([]);
});

test("a failed exercise comes back at the end until it is passed", () => {
  let session = startSession([1, 2, 3].map(id => exercise(id)));
  const order: number[] = [];
  for (const score of [0.5, 1, 0, 0.6, 1, 0.8]) {
    order.push(session.queue[0]!.id);
    session = recordScore(session, score);
  }
  expect(order).toEqual([1, 2, 3, 1, 3, 1]);
  expect(session.queue).toEqual([]);
  expect(recordScore(session, 1)).toBe(session);

  const { exercises, passed, firstScore } = sessionResults(session);
  expect(exercises.map(({ tries }) => tries)).toEqual([3, 1, 2]);
  expect(passed).toBe(3);
  expect(firstScore).toBe(50);
});

test("a session that stops early has open and failed exercises", () => {
  const session = recordScore(startSession([exercise(1), exercise(2)]), 0.4);
  expect(session.exercises.map(item => exerciseState(session, item))).toEqual([
    "failed",
    "open"
  ]);
  expect(sessionResults(session)).toMatchObject({ passed: 0, firstScore: 40 });
  expect(sessionResults(startSession([exercise(1)])).firstScore).toBe(0);
});

test.each([
  [0.8, "open", "correct", "Correct"],
  [0.799, "open", "partial", "Partly correct: 79%"],
  [0.05, "open", "partial", "Partly correct: 5%"],
  [0, "open", "wrong", "Not correct"],
  [0, "multiple_choice", "wrong", "Not correct"]
])("the score %s for %s is %s", (score, answer_type, kind, title) => {
  const solution = { answer_type } as Solution;
  expect(verdict({ score, solution }, false)).toEqual({ kind, title });
  expect(verdict({ score: 0, solution }, true).kind).toBe("unknown");
});

test.each([
  [100, "correct", "You were 100% sure, and you are correct."],
  [40, "correct", "You were only 40% sure, but you are correct."],
  [90, "wrong", "You were 90% sure, but your answer is not correct."],
  [50, "wrong", "You were only 50% sure, and your answer is not correct."],
  [60, "partial", "You were 60% sure, but your answer is only partly correct."],
  [100, "unknown", ""]
] as const)("a confidence of %s with %s", (confidence, kind, text) => {
  expect(confidenceText(confidence, kind)).toBe(text);
});
