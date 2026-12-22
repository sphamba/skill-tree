import { expect, test } from "vitest";

import {
  addExercises,
  confidenceText,
  exerciseState,
  recordScore,
  removeExercise,
  sessionResults,
  startSession,
  startStrengthening,
  updateExercise,
  verdict,
  type Session
} from "@/session";

type Exercise = Session["exercises"][number];
type Solution = Parameters<typeof verdict>[0]["solution"];

const exercise = (id: number, passed = false, changes = {}) =>
  ({ id, passed, last_attempt_at: null, ...changes }) as Exercise;
const ids = (exercises: Exercise[]) => exercises.map(({ id }) => id);

test("a session has the exercises that are not passed", () => {
  const { exercises, queue } = startSession([
    exercise(1, true),
    exercise(2, false, { last_attempt_at: "2026-03-01T10:00:00Z" }),
    exercise(3)
  ]);
  expect(ids(exercises)).toEqual([2, 3]);
  expect(ids(queue)).toEqual([2, 3]);
});

test("a session has all exercises if all are passed", () => {
  const all = [exercise(1, true), exercise(2, true)];
  expect(startSession(all).queue).toEqual(all);
  expect(startSession([]).queue).toEqual([]);
});

test("a session to strengthen has the oldest exercises, one of them difficult", () => {
  const used = (day: number, difficulty: number, changes = {}) =>
    exercise(day, true, {
      difficulty,
      last_attempt_at: `2026-03-0${day}T10:00:00Z`,
      ...changes
    });
  const pair = (...all: Exercise[]) => ids(startStrengthening(all).queue);
  expect(
    pair(used(2, 1), used(1, 2), used(3, 3), used(5, 4), used(4, 5))
  ).toEqual([1, 4]);
  expect(pair(used(4, 1), used(3, 1), used(2, 4), used(1, 5))).toEqual([2, 1]);
  expect(pair(used(3, 1), used(1, 1), used(2, 1))).toEqual([1, 2]);
  const unused = exercise(9, false, { difficulty: 2 });
  expect(pair(used(1, 1), unused, used(3, 3))).toEqual([9, 3]);
  expect(pair(used(1, 1, { correcting: true }), used(2, 2))).toEqual([2]);
  expect(pair()).toEqual([]);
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

test("the next try has the new question, and the results have the answered one", () => {
  const first = exercise(1, false, { text: "Old?", variant: 0 });
  const second = { ...first, text: "New?", variant: 1 };
  let session = recordScore(startSession([first, exercise(2)]), 0);
  session = updateExercise(session, second);
  expect(session.queue).toEqual([exercise(2), second]);
  expect(session.exercises[0]).toEqual(first);
  session = recordScore(recordScore(session, 1), 1);
  expect(session.exercises).toEqual([second, exercise(2)]);
  expect(sessionResults(session).exercises[0]!.tries).toBe(2);
});

test("a reported exercise leaves the session, and its correction comes at the end", () => {
  let session = recordScore(startSession([1, 2, 3].map(id => exercise(id))), 0);
  session = removeExercise(session, 1);
  expect(session.scores).toEqual({});
  const [two, three] = session.queue;
  const waiting = { ...exercise(1), correcting: true };
  const all = [waiting, two!, three!, exercise(5, true)];
  expect(addExercises(session, all)).toEqual(session);
  session = addExercises(session, [two!, three!, exercise(4)]);
  expect(ids(session.exercises)).toEqual([2, 3, 4]);
  expect(ids(session.queue)).toEqual([2, 3, 4]);

  expect(ids(startSession([waiting, exercise(2)]).queue)).toEqual([2]);
  // The other exercises are passed, so the session waits for the correction.
  expect(startSession([waiting, exercise(2, true)]).queue).toEqual([]);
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
