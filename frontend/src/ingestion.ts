import type { Schemas } from "@/api/client";

type Ingestion = Schemas["IngestionSummary"];
type Progress = Partial<
  Pick<Schemas["IngestionDetails"], "pages" | "pages_done">
>;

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

/** The ingestion that the user must see: the open one, or the one that writes exercises. */
export const currentIngestion = (
  ingestions: Ingestion[],
  subjectId?: number
) => {
  const own = ingestions.filter(({ subject_id }) => subject_id === subjectId);
  return own.find(isOpen) ?? own.find(({ step }) => step === "exercises");
};

export function ingestionText(ingestion: Ingestion & Progress): string {
  const { step, error, pages, pages_done = 0 } = ingestion;
  if (isPaused(ingestion)) return `Paused: ${error}`;
  switch (step) {
    case "reading":
      if (pages === undefined) return "Reading the document";
      if (pages === 0) return "Preparing the document";
      return pages_done < pages
        ? `Reading page ${pages_done + 1} of ${pages}`
        : "Completing the draft";
    case "review":
      return "A draft is ready for review";
    case "condensing":
      return "Reducing the draft";
    case "exercises":
      return "Writing the exercises";
    case "done":
      return "Completed";
    case "rejected":
      return "Draft rejected";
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
