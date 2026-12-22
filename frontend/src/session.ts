import type { Schemas } from "@/api/client";

type Exercise = Schemas["ExerciseRead"];
type AttemptResult = Pick<Schemas["AttemptResult"], "score" | "solution">;

const PASS_SCORE = 0.8;
export const isPassed = (score: number) => score >= PASS_SCORE;

/** The exercises that the learner does one after the other. */
export interface Session {
  /** With the question of the last try. */
  exercises: Exercise[];
  /**
   * The exercises that are not passed, with the question of the next try. The first one
   * is the present exercise.
   */
  queue: Exercise[];
  /** The scores of each exercise id, from the first try to the last try. */
  scores: Record<number, number[]>;
}

const isOpen = ({ passed, correcting }: Exercise) => !correcting && !passed;

const newSession = (exercises: Exercise[]): Session => ({
  exercises,
  queue: exercises,
  scores: {}
});

/**
 * Contains the exercises that are not passed, or all exercises if all are passed. An
 * exercise that the model corrects comes later.
 */
export function startSession(all: Exercise[]): Session {
  const isDone = all.every(({ passed }) => passed);
  return newSession(
    all.filter(item => (isDone ? !item.correcting : isOpen(item)))
  );
}

/**
 * Contains the two exercises that the learner did not use for the longest time. One of
 * them is in the more difficult half. The list goes from easy to difficult.
 */
export function startStrengthening(all: Exercise[]): Session {
  const ready = all.filter(({ correcting }) => !correcting);
  const lastUse = ({ last_attempt_at }: Exercise) =>
    last_attempt_at ? Date.parse(last_attempt_at) : 0;
  const oldest = ready.toSorted((a, b) => lastUse(a) - lastUse(b));
  const level = ready.at(-Math.floor(ready.length / 2))?.difficulty ?? 0;
  const difficult = oldest.find(({ difficulty }) => difficulty >= level);
  const other = oldest.find(item => item !== difficult);
  return newSession(ready.filter(item => item === difficult || item === other));
}

/** Takes an exercise and its scores out of the session, while the model corrects it. */
export function removeExercise(session: Session, removed: number): Session {
  const isOther = ({ id }: Exercise) => id !== removed;
  const { [removed]: _, ...scores } = session.scores;
  return {
    exercises: session.exercises.filter(isOther),
    queue: session.queue.filter(isOther),
    scores
  };
}

/** Adds the open exercises that the session does not have to the end. */
export function addExercises(session: Session, all: Exercise[]): Session {
  const added = all.filter(
    item => isOpen(item) && !session.exercises.some(({ id }) => id === item.id)
  );
  return {
    ...session,
    exercises: [...session.exercises, ...added],
    queue: [...session.queue, ...added]
  };
}

const replace = (exercises: Exercise[], item: Exercise) =>
  exercises.map(old => (old.id === item.id ? item : old));

/** Gives the next try of an exercise a new question. */
export const updateExercise = (session: Session, item: Exercise): Session => ({
  ...session,
  queue: replace(session.queue, item)
});

/** Saves the score of the present exercise. A failed exercise goes to the end. */
export function recordScore(session: Session, score: number): Session {
  const [present, ...others] = session.queue;
  if (!present) return session;
  return {
    exercises: replace(session.exercises, present),
    queue: isPassed(score) ? others : [...others, present],
    scores: {
      ...session.scores,
      [present.id]: [...(session.scores[present.id] ?? []), score]
    }
  };
}

export type ExerciseState = "passed" | "failed" | "open";

export function exerciseState(session: Session, { id }: Exercise) {
  const score = session.scores[id]?.at(-1);
  const state: ExerciseState =
    score === undefined ? "open" : isPassed(score) ? "passed" : "failed";
  return state;
}

const percent = (fraction: number) => Math.round(fraction * 100);

export function sessionResults(session: Session) {
  const exercises = session.exercises.map(exercise => ({
    exercise,
    state: exerciseState(session, exercise),
    tries: session.scores[exercise.id]?.length ?? 0
  }));
  const first = Object.values(session.scores).map(([score]) => score!);
  return {
    exercises,
    passed: exercises.filter(({ state }) => state === "passed").length,
    /** The average score of the first tries, in percent. */
    firstScore: percent(
      first.reduce((sum, score) => sum + score, 0) / (first.length || 1)
    )
  };
}

export type Verdict = "correct" | "partial" | "wrong" | "unknown";

export function verdict(
  { score, solution }: AttemptResult,
  dontKnow: boolean
): { kind: Verdict; title: string } {
  if (dontKnow) return { kind: "unknown", title: "Here is the solution" };
  if (isPassed(score)) return { kind: "correct", title: "Correct" };
  if (score > 0 && solution.answer_type === "open") {
    // 79.6% must not show as 80%, because 80% is correct.
    const shown = Math.min(percent(score), percent(PASS_SCORE) - 1);
    return { kind: "partial", title: `Partly correct: ${shown}%` };
  }
  return { kind: "wrong", title: "Not correct" };
}

/** Compares the confidence, in percent, with the result. */
export function confidenceText(confidence: number, kind: Verdict): string {
  if (kind === "unknown") return "";
  const sure = confidence > 50;
  const opinion = `You were ${sure ? "" : "only "}${confidence}% sure`;
  if (kind === "correct") {
    return `${opinion}, ${sure ? "and" : "but"} you are correct.`;
  }
  const answer =
    kind === "partial"
      ? "your answer is only partly correct"
      : "your answer is not correct";
  return `${opinion}, ${sure ? "but" : "and"} ${answer}.`;
}
