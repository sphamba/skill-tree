<template>
  <dialog
    ref="dialog"
    class="fixed-full drawing-screen"
    aria-label="Drawing"
    @cancel.prevent="close"
    @close="close"
    @contextmenu.prevent
  >
    <div class="column no-wrap full-height">
      <div class="row items-center q-pa-sm">
        <q-btn
          flat
          class="q-mr-auto"
          :icon-right="
            showsQuestion
              ? symRoundedKeyboardArrowUp
              : symRoundedKeyboardArrowDown
          "
          label="Question"
          :aria-expanded="showsQuestion"
          :aria-controls="id"
          @click="showsQuestion = !showsQuestion"
        />
        <drawing-buttons v-model="strokes" :disable />
        <q-btn
          flat
          :round="$q.screen.xs"
          :icon="symRoundedFitScreen"
          :label="$q.screen.xs ? undefined : 'Show all'"
          aria-label="Show all"
          @click="area!.showAll()"
        />
        <q-btn
          flat
          round
          :icon="symRoundedClose"
          aria-label="Close"
          @click="close"
        />
      </div>
      <div
        v-show="showsQuestion"
        :id
        role="region"
        aria-label="Question"
        tabindex="0"
        class="scroll q-px-md q-pb-sm question"
      >
        <markdown-text :text="question" />
      </div>
      <div class="col canvas">
        <drawing-area ref="area" v-model="strokes" :disable zoomable />
      </div>
    </div>
  </dialog>
</template>

<script setup lang="ts">
import {
  symRoundedClose,
  symRoundedKeyboardArrowUp,
  symRoundedKeyboardArrowDown,
  symRoundedFitScreen
} from "@quasar/extras/material-symbols-rounded";
import { onBeforeUnmount, onMounted, ref, useId, useTemplateRef } from "vue";

import type { Stroke } from "@/drawing";

import DrawingArea from "./DrawingArea.vue";
import DrawingButtons from "./DrawingButtons.vue";
import MarkdownText from "./MarkdownText.vue";

/** A layer above the app, with a drawing area that has no edges. */
const { disable } = defineProps<{ question: string; disable: boolean }>();
const strokes = defineModel<Stroke[]>({ required: true });
const emit = defineEmits<{ close: [] }>();

const id = useId();
const dialog = useTemplateRef("dialog");
const area = useTemplateRef("area");
const showsQuestion = ref(false);

let isOpen = false;

function leave() {
  if (!isOpen) return;
  isOpen = false;
  dialog.value!.close();
  emit("close");
}

function close() {
  if (!isOpen) return;
  leave();
  window.history.back();
}

/** The focus can be on the page body, for example after a click on the area. */
function undoWithKey(event: KeyboardEvent) {
  if (
    !(event.ctrlKey || event.metaKey) ||
    event.shiftKey ||
    event.altKey ||
    event.key.toLowerCase() !== "z"
  ) {
    return;
  }
  event.preventDefault();
  if (!disable && strokes.value.length) {
    strokes.value = strokes.value.slice(0, -1);
  }
}

onMounted(() => {
  dialog.value!.showModal();
  isOpen = true;
  // The Back button of a phone must close the layer. With the same state, the router does
  // not change the page or its scroll position.
  window.history.pushState(window.history.state, "");
  window.addEventListener("popstate", leave);
  window.addEventListener("keydown", undoWithKey);
});
onBeforeUnmount(() => {
  close();
  window.removeEventListener("popstate", leave);
  window.removeEventListener("keydown", undoWithKey);
});
</script>

<style scoped lang="scss">
.drawing-screen {
  background: var(--surface);
  animation: fade-in var(--leave-time);
}

.question {
  flex: none;
  max-height: 30svh;
}

.canvas {
  min-height: 0;
  border-top: 1px solid var(--line);
}
</style>
