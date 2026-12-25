<template>
  <div v-if="referenceAnswer" class="row q-col-gutter-lg">
    <section v-if="text || strokes.length" class="col-12 col-md-6">
      <h3 class="text-h6 q-mb-sm">Your answer</h3>
      <p v-if="text" class="answer break-word">{{ text }}</p>
      <drawing-lines
        v-if="strokes.length"
        class="drawing-answer"
        :strokes
        :view-box
        :style="{ maxWidth: `${box.width}px` }"
        aria-label="Your drawing"
      />
    </section>
    <section class="col-12 col-md">
      <h3 class="text-h6 q-mb-sm">Reference answer</h3>
      <markdown-text :text="referenceAnswer" />
    </section>
  </div>

  <template v-else>
    <q-tabs v-model="tab" no-caps inline-label align="justify">
      <q-tab
        name="text"
        :icon="symRoundedNotes"
        label="Text"
        :alert="!!text.trim()"
        :aria-label="text.trim() ? 'Text, with content' : 'Text'"
      />
      <q-tab
        name="drawing"
        :icon="symRoundedDraw"
        label="Drawing"
        :alert="!!strokes.length"
        :aria-label="strokes.length ? 'Drawing, with content' : 'Drawing'"
      />
    </q-tabs>
    <q-tab-panels
      v-model="tab"
      animated
      transition-prev="jump-right"
      transition-next="jump-left"
      class="q-mt-md"
    >
      <q-tab-panel name="text" class="q-pa-none">
        <q-input
          v-model="text"
          type="textarea"
          outlined
          rows="7"
          maxlength="10000"
          placeholder="Write your answer"
          aria-label="Your answer"
          :readonly="disable"
        />
      </q-tab-panel>
      <q-tab-panel name="drawing" class="q-pa-none">
        <drawing-pad v-model="strokes" :question :disable />
      </q-tab-panel>
    </q-tab-panels>
    <p class="text-secondary text-body2 q-mt-sm">
      You can use text and a drawing together.
    </p>
  </template>
</template>

<script setup lang="ts">
import {
  symRoundedDraw,
  symRoundedNotes
} from "@quasar/extras/material-symbols-rounded";
import { computed, ref } from "vue";

import { drawingBox, type Stroke } from "@/drawing";

import DrawingLines from "./DrawingLines.vue";
import DrawingPad from "./DrawingPad.vue";
import MarkdownText from "./MarkdownText.vue";

/** A text, a drawing, or both. With a reference answer, they show beside it. */
defineProps<{
  question: string;
  referenceAnswer?: string | undefined;
  disable: boolean;
}>();
const text = defineModel<string>("text", { required: true });
const strokes = defineModel<Stroke[]>("strokes", { required: true });

const tab = ref("text");
const box = computed(() => drawingBox(strokes.value));
const viewBox = computed(() =>
  [box.value.x, box.value.y, box.value.width, box.value.height].join(" ")
);
</script>

<style scoped lang="scss">
/* The header and the footer must not hide the field above the keyboard. */
:deep(textarea) {
  scroll-margin: 70px 0 190px;
}

.answer {
  white-space: pre-wrap;
}

.drawing-answer {
  display: block;
  width: 100%;
  max-height: 60svh;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 14px;
}
</style>
