import { ref, watch } from "vue";

export type AnswerInput = "text" | "drawing";

const KEY = "answer-input";
const stored = localStorage.getItem(KEY);

export const isTouch = window.matchMedia("(pointer: coarse)").matches;

/** How the learner gives a number or a formula. The last choice stays on the device. */
export const answerInput = ref<AnswerInput>(
  stored === "text" || stored === "drawing"
    ? stored
    : isTouch
      ? "drawing"
      : "text"
);

watch(answerInput, value => localStorage.setItem(KEY, value));
