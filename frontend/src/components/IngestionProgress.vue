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
    <page-progress
      v-if="ingestion.step === 'reading' && progress?.pages"
      :pages="progress.pages"
      class="q-mt-sm"
    />
  </section>
</template>

<script setup lang="ts">
import {
  symRoundedPause,
  symRoundedPlayArrow
} from "@quasar/extras/material-symbols-rounded";
import { computed, watch } from "vue";

import { api, type Schemas } from "@/api/client";
import { useLoad } from "@/composables/load";
import { usePolling } from "@/composables/polling";
import { ingestionStage, isPaused, isWorking } from "@/ingestion";

import PageProgress from "./PageProgress.vue";

/** What the app does in an ingestion, with the progress. */
const { ingestion } = defineProps<{
  ingestion: Schemas["IngestionSummary"];
  busy: boolean;
}>();
const emit = defineEmits<{ resume: [] }>();

const paused = computed(() => isPaused(ingestion));
const {
  data: progress,
  load,
  refresh
} = useLoad(() =>
  api("get", "/api/ingestions/{ingestion_id}/progress", {
    path: { ingestion_id: ingestion.id }
  })
);
const stage = computed(() => ingestionStage(ingestion, progress.value));
usePolling(refresh, () => ingestion.step === "reading" && !paused.value);
watch(
  () => ingestion.step === "reading" && paused.value,
  stopped => {
    if (stopped) void load();
  },
  { immediate: true }
);
</script>
