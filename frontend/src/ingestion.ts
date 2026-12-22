import type { Schemas } from "@/api/client";
import { plural } from "@/text";

type Ingestion = Schemas["IngestionSummary"];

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

/** The texts of the ingestion page. */
export function ingestionStage(ingestion: Ingestion): Stage {
  const { pages, pages_done, concepts, concepts_ready } = ingestion;
  const ready = `${concepts_ready} of ${plural(concepts, "concept")} of the subject`;
  switch (ingestion.step) {
    case "reading": {
      const read = pagesRead(ingestion);
      const note = `The draft can stay empty for some minutes, and then grow in large steps. ${LEAVE}`;
      if (!pages) {
        return {
          step: 1,
          title: "The app prepares the document",
          text: "It finds the text, equations and images. The number of pages is not known yet.",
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
        note: `This can take some minutes. ${LEAVE}`
      };
    case "exercises":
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
