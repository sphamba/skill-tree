import { Dialog } from "quasar";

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
