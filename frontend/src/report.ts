import { Dialog } from "quasar";

import type { Schemas } from "@/api/client";

/** Asks what is wrong in a lesson or an exercise. The answer is the text. */
export const askReport = (message: string, isRequired: boolean) =>
  Dialog.create({
    title: "Report an error",
    message,
    prompt: {
      model: "",
      type: "textarea",
      label: isRequired ? "What is wrong?" : "What is wrong? (optional)",
      outlined: true,
      maxlength: 500,
      counter: true,
      isValid: text => !isRequired || !!text.trim()
    },
    ok: { label: "Send the report", color: "primary" },
    cancel: { label: "Cancel", outline: true, color: "primary" }
  });

/** The parts that a correction can change. */
const corrected = (concept: Schemas["ConceptNode"]) =>
  JSON.stringify([
    concept.title,
    concept.description,
    concept.icon,
    concept.parent_ids,
    concept.prerequisite_ids
  ]);

/** The messages for the reports about concepts that the model examined between two trees. */
export const correctionResults = (
  old: Schemas["SubjectTree"] | undefined,
  tree: Schemas["SubjectTree"]
) =>
  tree.concepts.flatMap(concept => {
    const before = old?.concepts.find(({ id }) => id === concept.id);
    if (!before?.correcting || concept.correcting || concept.correction_error) {
      return [];
    }
    return corrected(before) === corrected(concept)
      ? `The model found no error in “${concept.title}”, so the concept did not change. If you are sure, report the error again with more details.`
      : `The concept “${concept.title}” is corrected.`;
  });
