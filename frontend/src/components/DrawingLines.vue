<template>
  <svg
    :viewBox
    role="img"
    fill="none"
    stroke="currentColor"
    :stroke-width="LINE_WIDTH"
    stroke-linecap="round"
    stroke-linejoin="round"
  >
    <path
      v-for="(stroke, index) in strokes"
      :key="index"
      v-memo="[stroke]"
      :d="strokePath(stroke)"
    />
  </svg>
</template>

<script setup lang="ts">
import { LINE_WIDTH, strokePath, type Stroke } from "@/drawing";

/** The lines of a drawing in the color of the text. */
defineProps<{ strokes: Stroke[]; viewBox: string }>();
</script>
