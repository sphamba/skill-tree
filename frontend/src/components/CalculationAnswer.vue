<template>
  <div v-if="solution" class="row q-col-gutter-lg">
    <section v-if="text" class="col-12 col-md-6">
      <h3 class="text-h6 q-mb-sm">Your answer</h3>
      <div class="result" :class="solved ? 'result--correct' : 'result--wrong'">
        <q-icon
          :name="solved ? symRoundedCheck : symRoundedClose"
          :color="solved ? 'positive' : 'negative'"
          size="24px"
          class="draw"
        />
        <markdown-text
          v-if="preview?.latex"
          class="formula"
          :text="formula(preview.latex, exercise.unit)"
        />
        <span v-else class="formula break-word">{{ text }}</span>
      </div>
    </section>
    <section class="col-12 col-md">
      <h3 class="text-h6 q-mb-sm">Solution</h3>
      <markdown-text
        class="formula q-mb-sm"
        :text="formula(solution.solution_latex, solution.unit)"
      />
      <markdown-text :text="solution.explanation" />
    </section>
  </div>

  <template v-else>
    <q-tabs v-model="input" no-caps inline-label align="justify">
      <q-tab name="text" :icon="symRoundedKeyboard" label="Text" />
      <q-tab name="drawing" :icon="symRoundedDraw" label="Drawing" />
    </q-tabs>

    <template v-if="input === 'drawing' && wasRead">
      <drawing-lines
        class="drawn q-mt-md"
        :strokes
        :view-box
        aria-label="Your drawing"
      />
      <q-btn
        flat
        :disable
        :icon="symRoundedDraw"
        label="Change the drawing"
        @click="change"
      />
    </template>
    <div v-else-if="input === 'drawing'" class="q-mt-md">
      <drawing-pad
        v-model="strokes"
        :question="exercise.text"
        :disable="disable || reading"
      />
      <q-btn
        outline
        class="full-width q-mt-sm"
        :disable="disable || !strokes.length"
        :loading="reading"
        label="Read the drawing"
        @click="read"
      />
      <p
        v-if="readError"
        ref="readProblem"
        role="alert"
        class="read-problem text-negative q-mt-sm q-mb-none"
      >
        <q-icon :name="symRoundedWarning" size="sm" />
        {{ readError }}
      </p>
    </div>

    <div v-if="hasField" class="q-mt-md">
      <p v-if="input === 'drawing' && wasRead" class="q-mb-sm">
        Compare this text with your drawing. If it is not the same, correct it.
      </p>
      <div class="row no-wrap items-center">
        <q-input
          ref="textInput"
          v-model="text"
          outlined
          no-error-icon
          hide-bottom-space
          class="col"
          maxlength="200"
          autocomplete="off"
          autocapitalize="off"
          autocorrect="off"
          spellcheck="false"
          aria-label="Your answer"
          :aria-describedby="`${id}-unit ${id}-preview ${id}-help`"
          :aria-invalid="!!preview?.problem"
          :error="!!preview?.problem"
          :readonly="disable"
        />
        <markdown-text
          v-if="exercise.unit"
          :id="`${id}-unit`"
          inline
          class="unit q-ml-md text-subtitle1"
          :text="exercise.unit"
        />
      </div>
      <div v-if="isTouch" class="row no-wrap q-mt-sm keys">
        <q-btn
          v-for="key in KEYS"
          :key="key.text"
          outline
          dense
          no-caps
          class="col"
          :label="key.label"
          :aria-label="key.name"
          :disable
          @mousedown.prevent
          @click="insert(key.text)"
        />
      </div>
      <div
        :id="`${id}-preview`"
        role="status"
        class="preview row items-center"
        :class="{ 'preview--old': isOld }"
      >
        <span v-if="preview?.problem" class="text-negative">
          {{ preview.problem }}
        </span>
        <markdown-text
          v-else-if="preview?.latex"
          class="formula"
          :text="formula(preview.latex)"
        />
        <span v-else class="text-secondary">
          The app shows here how it reads your answer.
        </span>
      </div>
      <div :id="`${id}-help`" class="text-secondary text-body2">
        <markdown-text :text="help" />
      </div>
    </div>
  </template>
</template>

<script setup lang="ts">
import {
  symRoundedCheck,
  symRoundedClose,
  symRoundedDraw,
  symRoundedKeyboard,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";
import type { QInput } from "quasar";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  ref,
  shallowRef,
  useId,
  useTemplateRef,
  watch
} from "vue";

import { api, errorMessage, type Schemas } from "@/api/client";
import { answerInput, isTouch } from "@/composables/answer-input";
import { drawingBox, drawingImage, type Stroke } from "@/drawing";

import DrawingLines from "./DrawingLines.vue";
import DrawingPad from "./DrawingPad.vue";
import MarkdownText from "./MarkdownText.vue";

/** A number or a formula. The learner types it, or draws it and confirms the text. */
const { exercise, solution = undefined } = defineProps<{
  exercise: Schemas["ExerciseRead"];
  /** With a solution, it shows beside the answer. */
  solution?: Schemas["CalculationQuestion"] | undefined;
  solved: boolean;
  disable: boolean;
}>();
const text = defineModel<string>("text", { required: true });
const strokes = defineModel<Stroke[]>("strokes", { required: true });

const PREVIEW_DELAY = 300; // milliseconds
const KEYS = [
  { text: "^", label: "xʸ", name: "Power" },
  { text: "/", label: "/", name: "Fraction" },
  { text: "√(", label: "√", name: "Square root" },
  { text: "π", label: "π", name: "Pi" },
  { text: "(", label: "(", name: "Open parenthesis" },
  { text: ")", label: ")", name: "Close parenthesis" }
];

const id = useId();
const input = answerInput;

const formula = (latex: string, unit = "") =>
  unit
    ? `$\\displaystyle ${latex}\\quad$ ${unit}`
    : `$\\displaystyle ${latex}$`;

const help = computed(() => {
  const symbols = exercise.symbols.map(({ name, latex }) =>
    name === latex ? `$${latex}$` : `$${latex}$ (type \`${name}\`)`
  );
  return symbols.length
    ? `Symbols: ${symbols.join(", ")}. Examples: \`2x^2\`, \`3/4\`, \`sqrt(2)\`.`
    : "Examples: `3/4`, `1.5e-3`, `sqrt(2)`, `2pi`.";
});

const preview = shallowRef<Schemas["AnswerPreview"]>();
const isOld = ref(false);
let timer: number | undefined;
let request = 0;

async function loadPreview(value: string) {
  const present = ++request;
  let result: Schemas["AnswerPreview"];
  try {
    result = await api("post", "/api/exercises/{exercise_id}/preview", {
      path: { exercise_id: exercise.id },
      body: { variant: exercise.variant, text: value }
    });
  } catch (reason) {
    result = {
      latex: null,
      problem: `The preview is not available. ${errorMessage(reason)}`
    };
  }
  if (present !== request) return;
  preview.value = result;
  isOld.value = false;
}

watch(text, value => {
  clearTimeout(timer);
  // A response to an older text must not show.
  request++;
  if (!value.trim()) {
    preview.value = undefined;
    isOld.value = false;
    return;
  }
  isOld.value = true;
  timer = window.setTimeout(() => void loadPreview(value), PREVIEW_DELAY);
});
onBeforeUnmount(() => clearTimeout(timer));

const reading = ref(false);
const readError = ref<string>();
const readProblem = useTemplateRef("readProblem");
const wasRead = ref(false);
const hasField = computed(
  () => input.value === "text" || wasRead.value || !!text.value
);

async function read() {
  reading.value = true;
  readError.value = undefined;
  try {
    const result = await api("post", "/api/exercises/{exercise_id}/reading", {
      path: { exercise_id: exercise.id },
      body: { variant: exercise.variant, drawing: drawingImage(strokes.value) }
    });
    if (solution) return;
    text.value = result.text;
    wasRead.value = true;
  } catch (reason) {
    readError.value = errorMessage(reason);
    await nextTick();
    readProblem.value?.scrollIntoView({ block: "nearest" });
  } finally {
    reading.value = false;
  }
}

function change() {
  text.value = "";
  wasRead.value = false;
}

/** The text must always agree with the drawing that the learner sees. */
watch(strokes, () => {
  text.value = "";
  readError.value = undefined;
});

const viewBox = computed(() => {
  const { x, y, width, height } = drawingBox(strokes.value);
  return [x, y, width, height].join(" ");
});

const textInput = useTemplateRef<QInput>("textInput");

function insert(characters: string) {
  const element = textInput.value!.getNativeElement() as HTMLInputElement;
  const { selectionStart, selectionEnd } = element;
  element.setRangeText(
    characters,
    selectionStart ?? element.value.length,
    selectionEnd ?? element.value.length,
    "end"
  );
  element.dispatchEvent(new Event("input", { bubbles: true }));
  element.focus();
}
</script>

<style scoped lang="scss">
/* The header and the footer must not hide the field above the keyboard, or a problem. */
.read-problem,
:deep(input) {
  scroll-margin: 70px 0 220px;
}

/* A long unit must not hide the field on a phone. */
.unit {
  max-width: 40%;
}

.keys {
  gap: 6px;

  .q-btn {
    min-width: 0;
    min-height: 44px;
    font-size: 1.0625rem;
  }
}

.drawn {
  display: block;
  width: 100%;
  height: 112px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 14px;
}

/* The height stays the same for a fraction and for a message of two lines. */
.preview {
  min-height: 76px;
  padding: 6px 0;
  overflow-x: auto;
  transition: opacity 0.2s;

  &--old {
    opacity: 0.5;
  }
}

.formula {
  min-width: 0;
  font-size: 1.1875rem;
}

.result {
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 60px;
  padding: 14px;
  background: var(--surface);
  border: 2px solid var(--q-negative);
  border-radius: 14px;

  &--correct {
    border-color: var(--q-positive);
    animation: jump var(--move-time);
  }

  &--wrong {
    border-style: dashed;
    animation: shake 0.3s;
  }
}
</style>
