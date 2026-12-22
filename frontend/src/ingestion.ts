import type { Schemas } from "@/api/client";
import { plural } from "@/text";

type Ingestion = Schemas["IngestionSummary"];
type Progress = Schemas["IngestionProgress"];
type Concept = Schemas["ConceptContent"];
type Theme = Schemas["ThemeContent"];

/** The letters are from the API. The sequence is that of the work. */
export const PAGE_STATES = {
  w: "Waits",
  c: "Text found",
  p: "Prepared",
  r: "Read",
  d: "In the draft",
  f: "Failed"
};
export type PageState = keyof typeof PAGE_STATES;

/** A concept has the dot of a page at the same point of its work. */
export const CONCEPT_DOTS = {
  waiting: "w",
  exercises: "c",
  lesson: "p",
  diagrams: "r",
  ready: "d",
  failed: "f"
} satisfies Record<Concept["state"], PageState>;
export const CONCEPT_STATES: Record<PageState, string> = {
  w: "Waits",
  c: "Writes the exercises",
  p: "Writes the lesson",
  r: "Draws the diagrams",
  d: "Ready",
  f: "Failed"
};

export const conceptText = ({ state, diagrams, diagrams_done }: Concept) =>
  CONCEPT_STATES[CONCEPT_DOTS[state]] +
  (state === "diagrams" ? `: ${diagrams_done} of ${diagrams}` : "");

/**
 * The concepts in work. Each one keeps its line, and a new one gets a free line. The free
 * lines go away when no concept waits.
 */
export function conceptsInWork(
  old: (Concept | undefined)[],
  themes: Theme[]
): (Concept | undefined)[] {
  const concepts = themes.flatMap(theme => theme.concepts);
  const working = concepts.filter(
    ({ state }) =>
      state === "exercises" || state === "lesson" || state === "diagrams"
  );
  const lines = old.map(line => working.find(({ id }) => id === line?.id));
  for (const concept of working) {
    if (lines.includes(concept)) continue;
    const free = lines.indexOf(undefined);
    lines[free < 0 ? lines.length : free] = concept;
  }
  const waits = concepts.some(({ state }) => state === "waiting");
  return waits && working.length ? lines : lines.filter(Boolean);
}

/** An open ingestion blocks other ingestions of the same subject. */
export const isOpen = ({ step }: Ingestion) =>
  step === "reading" || step === "review" || step === "condensing";

/** The app does work for the ingestion now. */
export const isWorking = ({ step, error }: Ingestion) =>
  !error &&
  (step === "reading" || step === "condensing" || step === "exercises");

export const isPaused = ({ step, error }: Ingestion) =>
  !!error &&
  (step === "reading" || step === "condensing" || step === "exercises");

/** The ingestion that the user must see: the open one, or the one that writes lessons. */
export const currentIngestion = (
  ingestions: Ingestion[],
  subjectId?: number
) => {
  const own = ingestions.filter(({ subject_id }) => subject_id === subjectId);
  return own.find(isOpen) ?? own.find(({ step }) => step === "exercises");
};

/** A page that failed is not in `pages_done`. */
const pagesRead = ({ pages_done, pages_failed }: Ingestion) =>
  pages_done + pages_failed;

export function ingestionText(ingestion: Ingestion): string {
  const { step, error, pages, concepts, concepts_ready } = ingestion;
  if (isPaused(ingestion)) return `Paused: ${error}`;
  switch (step) {
    case "reading": {
      if (pages === 0) return "Preparing the document";
      const read = pagesRead(ingestion);
      return read < pages
        ? `Reading page ${read + 1} of ${pages}`
        : "Completing the draft";
    }
    case "review":
      return "A draft is ready for review";
    case "condensing":
      return "Reducing the draft";
    case "exercises":
      return `Writing lessons: ${concepts_ready} of ${plural(concepts, "concept")}`;
    case "done":
      return "Completed";
    case "rejected":
      return "Draft rejected";
  }
}

export interface Stage {
  /** One of three steps. The end states have none. */
  step?: number;
  title: string;
  text?: string;
  /** From 0 to 1. It is missing if the end of the work is not known. */
  value?: number;
  note: string;
}

const LEAVE = "You can leave this page. The work continues.";

/** What the app does before it reads the first page. */
function preparation({
  activity,
  pages
}: Progress): Pick<Stage, "text" | "value"> {
  const part = (waiting: RegExp) => {
    const done = pages.replace(waiting, "").length;
    return {
      done: `Pages: ${done} of ${pages.length}`,
      ...(done && { value: done / pages.length })
    };
  };
  switch (activity) {
    case "queued":
      return { text: "It waits for the preparation of a different document." };
    case "converting": {
      if (!pages) {
        return {
          text: "It opens the document. The number of pages is not known yet."
        };
      }
      const { done, ...value } = part(/w/g);
      return { text: `It finds the text and images. ${done}`, ...value };
    }
    case "formulas": {
      const { done, ...value } = part(/[wc]/g);
      return { text: `It examines the equations. ${done}`, ...value };
    }
    default:
      return { text: "It saves the pages." };
  }
}

/** The texts of the ingestion page. The progress is only for the first step. */
export function ingestionStage(
  ingestion: Ingestion,
  progress?: Progress
): Stage {
  const { pages, pages_done, concepts, concepts_ready, concepts_failed } =
    ingestion;
  const ready = `${concepts_ready} of ${plural(concepts, "concept")} of the subject`;
  switch (ingestion.step) {
    case "reading": {
      const read = pagesRead(ingestion);
      const note = `The draft can stay empty for a few minutes, and then grow in large steps. ${LEAVE}`;
      if (!pages) {
        return {
          step: 1,
          title: "The app prepares the document",
          text: "It finds the text, equations and images.",
          ...(progress && preparation(progress)),
          note
        };
      }
      if (read >= pages) {
        return {
          step: 1,
          title: "The app completes the draft",
          text: "It improves the structure and writes the descriptions.",
          note: LEAVE
        };
      }
      return {
        step: 1,
        title: "The app reads the document",
        text: `Pages in the draft: ${pages_done} of ${pages}`,
        ...(read && { value: read / pages }),
        note
      };
    }
    case "review":
      return {
        step: 2,
        title: "Examine the draft",
        note: "Select a concept to see its text and its sources. The subject changes only after you approve the draft."
      };
    case "condensing":
      return {
        step: 2,
        title: "The app condenses the draft",
        text: "It merges related concepts and writes their descriptions.",
        note: `This can take a few minutes. ${LEAVE}`
      };
    case "exercises":
      if (concepts && concepts_ready + concepts_failed === concepts) {
        return {
          step: 3,
          title: "The app draws the icons",
          text: `Ready: ${ready}`,
          note: `The skill tree shows an icon for each theme and concept. This can take a few minutes. ${LEAVE} You can start to learn now.`
        };
      }
      return {
        step: 3,
        title: "The app writes the lessons and exercises",
        text: `Ready: ${ready}`,
        ...(concepts && { value: concepts_ready / concepts }),
        note: `For a large document, this can take 30 minutes or more. ${LEAVE} You can start to learn now, because each concept is ready when its lesson and exercises are ready.`
      };
    case "done":
      return {
        title: "The ingestion is complete",
        text: `Ready: ${ready}`,
        note: "The concepts of the document are in the subject."
      };
    case "rejected":
      return {
        title: "You rejected the draft",
        note: "The subject did not change. The document stays in your library, and you can read it again."
      };
  }
}

export type SourceStatus = "open" | "included" | "rejected" | "absent";

/** The relation of a document to a subject. The ingestions start with the newest. */
export function sourceStatus(
  source: Schemas["SourceSummary"],
  subjectId: number,
  ingestions: Ingestion[]
): SourceStatus {
  const own = ingestions.filter(
    ({ subject_id, source_id }) =>
      subject_id === subjectId && source_id === source.id
  );
  if (own.some(isOpen)) return "open";
  if (own.some(({ step }) => step !== "rejected")) return "included";
  if (own.length) return "rejected";
  return source.subject_ids.includes(subjectId) ? "included" : "absent";
}
