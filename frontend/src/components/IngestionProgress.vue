<template>
  <section>
    <div v-if="stage.step" class="text-body2 text-secondary">
      Step {{ stage.step }} of 3
    </div>
    <div role="status">
      <h2 class="text-h5" :class="{ 'text-negative': paused }">
        <q-icon v-if="paused" :name="symRoundedPause" />
        {{ paused ? "The ingestion is paused" : stage.title }}
      </h2>
    </div>

    <template v-if="paused">
      <p class="q-mt-sm break-word">{{ ingestion.error }}</p>
      <p class="text-secondary">
        {{
          ingestion.step === "exercises"
            ? "The lessons that are ready are safe."
            : "The draft is safe."
        }}
        Correct the problem, then resume.
      </p>
      <q-btn
        color="primary"
        :icon="symRoundedPlayArrow"
        label="Resume"
        :loading="busy"
        @click="emit('resume')"
      />
    </template>
    <template v-else>
      <p v-if="stage.text" class="q-my-sm">{{ stage.text }}</p>
      <q-linear-progress
        v-if="isWorking(ingestion)"
        :value="stage.value ?? 0"
        :indeterminate="stage.value === undefined"
        :aria-label="stage.title"
        class="q-mb-sm"
      />
      <p class="text-body2 text-secondary q-mt-sm">{{ stage.note }}</p>
    </template>
  </section>
</template>

<script setup lang="ts">
import {
  symRoundedPause,
  symRoundedPlayArrow
} from "@quasar/extras/material-symbols-rounded";
import { computed } from "vue";

import type { Schemas } from "@/api/client";
import { ingestionStage, isPaused, isWorking } from "@/ingestion";

/** What the app does in an ingestion, with the progress. */
const { ingestion, failedPages } = defineProps<{
  ingestion: Schemas["IngestionSummary"];
  /** The number of pages that the app could not read. */
  failedPages: number;
  busy: boolean;
}>();
const emit = defineEmits<{ resume: [] }>();

const paused = computed(() => isPaused(ingestion));
const stage = computed(() => ingestionStage(ingestion, failedPages));
</script>
