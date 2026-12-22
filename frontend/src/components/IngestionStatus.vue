<template>
  <q-btn
    :to="{
      name: 'ingestion',
      params: {
        subjectId: ingestion.subject_id,
        ingestionId: ingestion.id
      }
    }"
    unelevated
    :rounded="false"
    align="left"
    padding="9px 14px"
    class="ingestion-status"
  >
    <span class="row no-wrap items-center">
      <q-icon
        :name="icon"
        :color="isPaused(current) ? 'negative' : undefined"
      />
      <span class="q-mx-sm text-left break-word" role="status">
        {{ ingestionText(current) }}
      </span>
      <q-icon :name="symRoundedChevronRight" />
    </span>
  </q-btn>
</template>

<script setup lang="ts">
import {
  symRoundedChevronRight,
  symRoundedDescription,
  symRoundedRateReview,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";
import { computed, watch } from "vue";

import { api, type Schemas } from "@/api/client";
import { useLoad } from "@/composables/load";
import { usePolling } from "@/composables/polling";
import { ingestionText, isPaused, isWorking } from "@/ingestion";
import { useLibraryStore } from "@/stores/library";

/** The live state of an ingestion, with a link to its page. */
const { ingestion } = defineProps<{ ingestion: Schemas["IngestionSummary"] }>();

const library = useLibraryStore();
const { data, load } = useLoad(() =>
  api("get", "/api/ingestions/{ingestion_id}", {
    path: { ingestion_id: ingestion.id }
  })
);
const current = computed(() =>
  data.value?.id === ingestion.id ? data.value : ingestion
);
usePolling(load, () => isWorking(current.value));
watch(
  () => current.value.step,
  step => {
    if (step !== ingestion.step) void library.load();
  }
);

const icon = computed(() =>
  isPaused(current.value)
    ? symRoundedWarning
    : current.value.step === "review"
      ? symRoundedRateReview
      : symRoundedDescription
);
</script>

<style scoped lang="scss">
.ingestion-status {
  background: var(--raised);
  border: 1px solid var(--line);
  border-radius: $generic-border-radius;
}
</style>
