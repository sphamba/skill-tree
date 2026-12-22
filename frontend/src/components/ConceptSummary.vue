<template>
  <div>
    <header class="row no-wrap items-start q-pa-md">
      <app-icon
        :item="concept"
        size="60px"
        :class="{ 'q-avatar--outlined': status !== 'completed' }"
        class="panel-icon"
        :data-share="`concept-${concept.id}-icon`"
      />
      <div class="col q-ml-md">
        <h2 class="text-h5 break-word">
          <span class="share-title" :data-share="`concept-${concept.id}-title`">
            {{ concept.title }}
          </span>
        </h2>
        <div
          class="text-weight-medium q-mt-xs"
          :class="
            status === 'locked' || status === 'outside'
              ? 'text-secondary'
              : 'text-theme'
          "
        >
          <q-icon :name="STATUS[status].icon" size="xs" />
          {{ STATUS[status].label }}
        </div>
        <div v-if="strengthen" class="text-weight-medium q-mt-xs">
          <q-icon :name="STRENGTHEN.icon" size="xs" />
          {{ STRENGTHEN.label }}
        </div>
        <div
          v-if="!concept.from_sources && status !== 'outside'"
          class="text-secondary q-mt-xs"
        >
          <q-icon :name="STATUS.outside.icon" size="xs" />
          {{ STATUS.outside.label }}
        </div>
      </div>
      <q-btn
        flat
        round
        :icon="symRoundedClose"
        aria-label="Close"
        @click="emit('close')"
      />
    </header>

    <div class="q-px-md column gap-md">
      <markdown-text :text="concept.description" />
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
import { symRoundedClose } from "@quasar/extras/material-symbols-rounded";

import type { Schemas } from "@/api/client";
import { STATUS, STRENGTHEN, type ConceptStatus } from "@/tree";

import AppIcon from "./AppIcon.vue";
import MarkdownText from "./MarkdownText.vue";

/** The icon, title, status and description of a concept. The color comes from the theme around it. */
defineProps<{
  concept: Schemas["ConceptNode"];
  status: ConceptStatus;
  strengthen?: boolean;
}>();
const emit = defineEmits<{ close: [] }>();
</script>

<style scoped lang="scss">
.panel-icon.q-avatar--outlined {
  color: var(--theme);
}
</style>
