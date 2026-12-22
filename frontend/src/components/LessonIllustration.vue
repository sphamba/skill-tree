<template>
  <zoom-view
    v-if="illustration.type !== 'video'"
    :label="alt"
    :corner="illustration.type === 'equation'"
  >
    <div v-if="illustration.type === 'diagram'" role="img" :aria-label="alt">
      <app-drawing :svg="illustration.source" title="" />
    </div>
    <img
      v-else-if="illustration.type === 'image'"
      :src="`/api/sources/${illustration.source_id}/images/${illustration.source_image_id}`"
      :alt
    />
    <div
      v-else-if="illustration.type === 'equation'"
      role="group"
      :aria-label="alt"
      class="equation"
    >
      <markdown-text :text="`$$\n${illustration.latex.trim()}\n$$`" />
    </div>
  </zoom-view>
</template>

<script setup lang="ts">
import { computed } from "vue";

import type { Schemas } from "@/api/client";

import AppDrawing from "./AppDrawing.vue";
import MarkdownText from "./MarkdownText.vue";
import ZoomView from "./ZoomView.vue";

/** The picture, equation or diagram of a lesson page. */
const { illustration } = defineProps<{
  illustration: Schemas["LessonPageRead"]["illustration"];
}>();
const alt = computed(() => illustration.alt);
</script>

<style scoped lang="scss">
/* A picture can have transparent parts and black lines. */
img {
  display: block;
  max-width: 100%;
  max-height: inherit;
  margin: 0 auto;
  color: #000;
  background: #fff;
  border-radius: 6px;
}

.equation {
  font-size: 1.25rem;

  @media (min-width: $breakpoint-md-min) {
    font-size: 1.5rem;
  }
}
</style>
