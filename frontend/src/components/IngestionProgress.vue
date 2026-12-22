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
      <template v-if="ingestion.step === 'exercises' && inWork.length">
        <h3 class="text-subtitle1 q-mt-md">Now</h3>
        <ul class="now q-mb-md">
          <li v-for="(concept, line) in inWork" :key="line">
            <template v-if="concept">
              <div class="ellipsis">{{ concept.title }}</div>
              <div class="text-body2 text-secondary">
                {{ conceptText(concept) }}
              </div>
            </template>
          </li>
        </ul>
      </template>
      <p class="text-body2 text-secondary q-mt-sm">{{ stage.note }}</p>
    </template>
    <page-progress
      v-if="ingestion.step === 'reading' && progress?.pages"
      :pages="progress.pages"
      class="q-mt-sm"
    />
    <concept-progress
      v-if="ingestion.step === 'exercises' && themes?.length"
      :themes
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
import {
  conceptsInWork,
  conceptText,
  ingestionStage,
  isPaused,
  isWorking
} from "@/ingestion";

import ConceptProgress from "./ConceptProgress.vue";
import PageProgress from "./PageProgress.vue";

/** What the app does in an ingestion, with the progress. */
const { ingestion } = defineProps<{
  ingestion: Schemas["IngestionSummary"];
  busy: boolean;
}>();
const emit = defineEmits<{ resume: [] }>();

const paused = computed(() => isPaused(ingestion));
const path = computed(() => ({ ingestion_id: ingestion.id }));
const {
  data: progress,
  load: loadPages,
  refresh: refreshPages
} = useLoad(() =>
  api("get", "/api/ingestions/{ingestion_id}/progress", { path: path.value })
);
const {
  data: themes,
  load: loadConcepts,
  refresh: refreshConcepts
} = useLoad(() =>
  api("get", "/api/ingestions/{ingestion_id}/content", { path: path.value })
);
const stage = computed(() => ingestionStage(ingestion, progress.value));
const inWork = computed<ReturnType<typeof conceptsInWork>>(old =>
  conceptsInWork(old ?? [], themes.value ?? [])
);

for (const [step, load, refresh] of [
  ["reading", loadPages, refreshPages],
  ["exercises", loadConcepts, refreshConcepts]
] as const) {
  usePolling(refresh, () => ingestion.step === step && !paused.value);
  watch(
    () => ingestion.step === step && paused.value,
    stopped => {
      if (stopped) void load();
    },
    { immediate: true }
  );
}
</script>

<style scoped lang="scss">
.now {
  padding-left: 0;
  margin-top: 0;
  list-style: none;

  > li {
    min-height: 54px;
  }
}
</style>
