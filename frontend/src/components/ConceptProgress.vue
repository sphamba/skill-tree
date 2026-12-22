<template>
  <dot-progress
    label="Progress of each concept"
    :names="CONCEPT_STATES"
    :lines
    titled
    :summary="`One dot for each of the ${plural(concepts.length, 'concept')}`"
    hint="Point to a dot to see its concept and its state."
    :describe
  />
</template>

<script setup lang="ts">
import { computed } from "vue";

import type { Schemas } from "@/api/client";
import { CONCEPT_DOTS, CONCEPT_STATES, conceptText } from "@/ingestion";
import { plural } from "@/text";

import DotProgress from "./DotProgress.vue";

/** One dot for each concept, in groups with the title of the theme. */
const { themes } = defineProps<{ themes: Schemas["ThemeContent"][] }>();

const concepts = computed(() => themes.flatMap(({ concepts }) => concepts));
const lines = computed(() =>
  themes.map(({ title, concepts }) => ({
    title,
    states: concepts.map(({ state }) => CONCEPT_DOTS[state]).join("")
  }))
);

function describe(index: number) {
  const concept = concepts.value[index];
  return concept && `${conceptText(concept)}. ${concept.title}`;
}
</script>
