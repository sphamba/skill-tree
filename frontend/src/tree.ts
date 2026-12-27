import {
  symRoundedAdd,
  symRoundedCheck,
  symRoundedEdit,
  symRoundedFitnessCenter,
  symRoundedLock,
  symRoundedPlayArrow,
  symRoundedQuestionMark,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";

import type { Schemas } from "@/api/client";
import { conceptStatuses, isCounted, nextConcept } from "@/learning";
import type { Box } from "@/tree-layout";

export type Key = string | number;

export interface TreeTheme {
  id: Key;
  title: string;
  icon?: string | null;
  /** A short text below the title, for example the progress. */
  note?: string;
}

export interface TreeConcept {
  id: Key;
  theme: Key;
  title: string;
  icon?: string | null;
  /** The parents (same theme) and the prerequisites (other themes). */
  requires: Key[];
  status: ConceptStatus;
  /** The number of exercises. Without it, the tree shows no progress. */
  exercises?: number;
  passed?: number;
  /** The app could not write the lesson or the exercises. */
  failed?: boolean;
  /** The learner completed the concept, and it is time to repeat it. */
  strengthen?: boolean;
}

/** The first four are for learning, and the last three are for a draft. */
export type ConceptStatus =
  | "completed"
  | "available"
  | "locked"
  | "outside"
  | "existing"
  | "changed"
  | "new";

export const STATUS: Record<
  ConceptStatus,
  { label: string; icon: string; badge?: boolean }
> = {
  completed: { label: "Completed", icon: symRoundedCheck },
  available: { label: "Available", icon: symRoundedPlayArrow },
  locked: { label: "Locked", icon: symRoundedLock, badge: true },
  existing: { label: "Already in the subject", icon: symRoundedCheck },
  changed: { label: "Changed", icon: symRoundedEdit, badge: true },
  new: { label: "New", icon: symRoundedAdd, badge: true },
  outside: {
    label: "Not explained in your documents",
    icon: symRoundedQuestionMark,
    badge: true
  }
};

/** The mark of a concept that failed. The concept also has a status. */
export const FAILED = {
  label: "Content not complete",
  icon: symRoundedWarning
};

/** The mark of a completed concept that the learner must repeat now. */
export const STRENGTHEN = {
  label: "To strengthen",
  icon: symRoundedFitnessCenter
};

export const isFilled = (status: ConceptStatus) =>
  status === "completed" || status === "existing" || status === "changed";

/** A thick colored line goes to a concept that is unlocked, started or in the subject. */
export const isReached = ({ status, passed }: TreeConcept) =>
  isFilled(status) || status === "available" || !!passed;

export const exerciseCount = ({ status, exercises, passed = 0 }: TreeConcept) =>
  exercises && (status === "available" || (status === "locked" && passed))
    ? `${passed}/${exercises}`
    : undefined;

/** The themes and concepts of a subject, with the progress of the learner. */
export function progressTree(tree: Schemas["SubjectTree"]) {
  const statuses = conceptStatuses(tree);
  const themes: TreeTheme[] = tree.themes.map(theme => {
    const own = tree.concepts.filter(
      concept => concept.theme_id === theme.id && isCounted(concept)
    );
    const completed = own.filter(concept => concept.completed);
    return { ...theme, note: `${completed.length} of ${own.length}` };
  });
  const concepts: TreeConcept[] = tree.concepts.map(concept => ({
    id: concept.id,
    theme: concept.theme_id,
    title: concept.title,
    icon: concept.icon,
    requires: [...concept.parent_ids, ...concept.prerequisite_ids],
    status: statuses.get(concept.id)!,
    exercises: concept.exercises,
    passed: concept.exercises_passed,
    failed: concept.content_state === "failed",
    strengthen: tree.to_strengthen.includes(concept.id)
  }));
  return { themes, concepts };
}

/** What the learner sees while the tree changes, part by part. */
export interface TreeChange {
  /** The concept where the change starts. */
  completed: Key | undefined;
  /** The new tree without the change. */
  before: {
    themes: TreeTheme[];
    concepts: TreeConcept[];
    next: Key | undefined;
  };
  /** 0: nothing, 1: the completed concept, 2: its lines, 3: all other changes. */
  part: number;
}

/**
 * The last completion between two trees, with the concepts that it unlocks. Without a
 * completion, only the unlocked concepts change. `practiced` has the latest concept last.
 */
export function treeChange(
  old: Schemas["SubjectTree"],
  tree: Schemas["SubjectTree"],
  practiced: number[]
): TreeChange | undefined {
  const known = new Map(old.concepts.map(concept => [concept.id, concept]));
  const done = tree.concepts
    .filter(({ id, completed }) => completed && !known.get(id)?.completed)
    .map(({ id }) => id);
  const completed = practiced.findLast(id => done.includes(id)) ?? done.at(-1);
  if (completed !== undefined) {
    const passed = known.get(completed)?.exercises_passed ?? 0;
    const before = {
      ...tree,
      concepts: tree.concepts.map(concept =>
        concept.id === completed
          ? { ...concept, completed: false, exercises_passed: passed }
          : concept
      )
    };
    return {
      completed,
      before: { ...progressTree(before), next: nextConcept(before)?.id },
      part: 0
    };
  }
  const statuses = conceptStatuses(old);
  const { themes, concepts } = progressTree(tree);
  const locked = concepts.map(concept =>
    concept.status === "available" &&
    statuses.get(Number(concept.id)) === "locked"
      ? { ...concept, status: "locked" as const }
      : concept
  );
  if (locked.every((concept, index) => concept === concepts[index])) {
    return undefined;
  }
  return {
    completed,
    before: { themes, concepts: locked, next: nextConcept(old)?.id },
    part: 0
  };
}

export interface Neighbors {
  /** The required concepts in other themes. */
  needs: TreeConcept[];
  /** The concepts in other themes that require this concept. */
  opens: TreeConcept[];
}

/** The links of the concepts of one theme to concepts that are not on the same screen. */
export function neighborsOutside(
  concepts: TreeConcept[],
  theme: Key
): Map<Key, Neighbors> {
  const others = concepts.filter(concept => concept.theme !== theme);
  return new Map(
    concepts
      .filter(concept => concept.theme === theme)
      .map(({ id, requires }) => [
        id,
        {
          needs: others.filter(other => requires.includes(other.id)),
          opens: others.filter(other => other.requires.includes(id))
        }
      ])
  );
}

/** The number of characters of average width that need the same space as the word. */
const wordLength = (word: string) =>
  word.length + (word.match(/[mw@]/gi)?.length ?? 0) * 0.6;

/** The lines that a text needs, with the length of the longest line in characters. */
export function wrapText(text: string, max: number) {
  let lines = 1;
  let used = 0;
  let longest = 0;
  let hasLongWord = false;
  for (const word of text.split(/\s+/).map(wordLength)) {
    if (used && used + 1 + word > max) {
      lines++;
      used = 0;
    }
    used += (used ? 1 : 0) + word;
    // The browser divides a word that is longer than the line.
    lines += Math.ceil(used / max) - 1;
    hasLongWord ||= word > max;
    longest = Math.max(longest, Math.min(used, max));
    used = used % max || max;
  }
  return { lines, longest, hasLongWord };
}

export interface TextSize {
  widths: number[];
  character: number;
  line: number;
}

/** The first width that gives three lines or fewer without divided words, or the last width. */
export function measureText(
  text: string,
  { widths, character, line }: TextSize
) {
  const options = widths.map(width =>
    wrapText(text, Math.floor(width / character))
  );
  const { lines, longest } =
    options.find(option => option.lines <= 3 && !option.hasLongWord) ??
    options.at(-1)!;
  // One more character, because the width of a character is an average.
  return { width: Math.ceil((longest + 1) * character), height: lines * line };
}

export const PORT_HEIGHT = 44;
export const PORT_WIDTH = 118;
export const TITLE_GAP = 13;

/** The circle is at the center, the title at its right, and the neighbors above and below. */
export function conceptBox(
  radius: number,
  title: { width: number; height: number },
  { needs, opens }: Neighbors = { needs: [], opens: [] }
): Box {
  const half = Math.max(radius + 8, title.height / 2);
  return {
    left: radius + 6,
    right:
      radius +
      TITLE_GAP +
      Math.max(title.width, needs.length + opens.length ? PORT_WIDTH : 0),
    up: half + needs.length * PORT_HEIGHT,
    down: half + opens.length * PORT_HEIGHT
  };
}
