<template>
  <div>
    <div ref="pad" class="pad overflow-hidden">
      <drawing-area ref="area" v-model="strokes" :disable />
    </div>
    <div class="row justify-end">
      <drawing-buttons v-model="strokes" :disable />
      <q-btn
        flat
        :disable
        :icon="symRoundedFullscreen"
        label="Full screen"
        aria-haspopup="dialog"
        @click="isFull = true"
      />
    </div>
    <drawing-screen
      v-if="isFull"
      v-model="strokes"
      :question
      :disable
      @close="close"
    />
  </div>
</template>

<script setup lang="ts">
import { symRoundedFullscreen } from "@quasar/extras/material-symbols-rounded";
import { onMounted, ref, useTemplateRef } from "vue";

import type { Stroke } from "@/drawing";

import DrawingArea from "./DrawingArea.vue";
import DrawingButtons from "./DrawingButtons.vue";
import DrawingScreen from "./DrawingScreen.vue";

/** An area to draw with a mouse, a finger or a pen. */
const { disable = false } = defineProps<{
  /** Markdown. The full screen shows it. */
  question: string;
  disable?: boolean;
}>();
const strokes = defineModel<Stroke[]>({ required: true });

const pad = useTemplateRef("pad");
// A touch on the area draws and does not scroll, so all of it must be in view.
onMounted(() => pad.value!.scrollIntoView({ block: "nearest" }));

const area = useTemplateRef("area");
const isFull = ref(false);

function close() {
  isFull.value = false;
  area.value!.showAll();
}
</script>

<style scoped lang="scss">
.pad {
  height: clamp(220px, 38svh, 420px);
  border: 2px solid var(--outline);
  border-radius: 14px;
  /* The buttons below the area are in view too. */
  scroll-margin: 32px 0 60px;
}
</style>
