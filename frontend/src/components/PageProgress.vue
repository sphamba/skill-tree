<template>
  <dot-progress
    label="Progress of each page"
    :names="PAGE_STATES"
    :lines
    :summary="`One dot for each of the ${plural(pages.length, 'page')}`"
    hint="Point to a dot to see its page and its state."
    :describe
  />
</template>

<script setup lang="ts">
import { computed } from "vue";

import { PAGE_STATES, type PageState } from "@/ingestion";
import { plural } from "@/text";

import DotProgress from "./DotProgress.vue";

/** One dot for each page of a document. */
const { pages } = defineProps<{ pages: string }>();

const ROW = 50;
const lines = computed(() =>
  (pages.match(/.{1,50}/g) ?? []).map((states, row) => ({
    title: `${row * ROW + 1}`,
    states
  }))
);

function describe(index: number) {
  const state = pages[index] as PageState | undefined;
  return state && `Page ${index + 1}: ${PAGE_STATES[state]}`;
}
</script>
