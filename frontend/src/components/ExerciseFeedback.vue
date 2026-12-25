<template>
  <div class="feedback scroll q-mb-md">
    <div class="row no-wrap items-start">
      <q-icon
        :name="styles[shown.kind].icon"
        size="26px"
        class="mark q-mr-md"
        :class="[
          styles[shown.kind].color,
          { 'mark--correct': shown.kind === 'correct' }
        ]"
      />
      <div class="col">
        <h2 class="text-h5">{{ shown.title }}</h2>
        <p class="q-mb-none">
          {{ confidenceText(confidence, shown.kind) }}
          <template v-if="!isPassed(result.score)">
            This exercise comes back at the end.
          </template>
        </p>
      </div>
    </div>
    <markdown-text
      v-if="result.feedback"
      :text="result.feedback"
      class="q-mt-sm"
    />
    <q-expansion-item
      v-if="result.references.length"
      :default-opened="shown.kind !== 'correct'"
      label="References"
      header-class="text-subtitle1 q-px-sm"
    >
      <reference-list :references="result.references" />
    </q-expansion-item>
    <q-btn
      flat
      color="secondary"
      :icon="symRoundedFlag"
      label="Report an error"
      @click="emit('report')"
    />
  </div>
</template>

<script setup lang="ts">
import {
  symRoundedCheck,
  symRoundedClose,
  symRoundedFlag,
  symRoundedMenuBook,
  symRoundedRemove
} from "@quasar/extras/material-symbols-rounded";
import { computed } from "vue";

import type { Schemas } from "@/api/client";
import { confidenceText, isPassed, verdict, type Verdict } from "@/session";

import MarkdownText from "./MarkdownText.vue";
import ReferenceList from "./ReferenceList.vue";

/** The result of a checked answer, with the source pages. */
const { result, dontKnow } = defineProps<{
  result: Schemas["AttemptResult"];
  /** In percent. */
  confidence: number;
  dontKnow: boolean;
}>();
const emit = defineEmits<{ report: [] }>();

const shown = computed(() => verdict(result, dontKnow));

const styles: Record<Verdict, { icon: string; color: string }> = {
  correct: { icon: symRoundedCheck, color: "bg-positive" },
  partial: { icon: symRoundedRemove, color: "bg-warning" },
  wrong: { icon: symRoundedClose, color: "bg-negative" },
  unknown: { icon: symRoundedMenuBook, color: "bg-primary" }
};
</script>

<style scoped lang="scss">
.feedback {
  max-height: 42svh;
}

.mark {
  width: 42px;
  height: 42px;
  box-sizing: border-box;
  padding: 8px;
  color: var(--page);
  border-radius: 50%;

  &--correct {
    animation: pop var(--move-time) var(--spring);

    :deep(svg) {
      animation: draw var(--move-time) 0.1s backwards;
    }
  }
}
</style>
