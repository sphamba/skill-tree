<template>
  <section :style="color" :aria-label="concept.title">
    <header class="row no-wrap items-start q-pa-md">
      <app-icon :item="concept" size="60px" />
      <div class="col q-ml-md">
        <h2 class="text-h5 break-word">{{ concept.title }}</h2>
        <div class="text-weight-medium q-mt-xs">
          <q-icon :name="STATUS[concept.status].icon" size="xs" />
          {{ STATUS[concept.status].label }}
        </div>
        <div class="text-body2 text-theme">{{ theme }}</div>
      </div>
      <q-btn
        flat
        round
        :icon="symRoundedClose"
        aria-label="Close"
        @click="emit('close')"
      />
    </header>

    <div class="q-px-md q-pb-md column gap-md">
      <div v-if="before.title !== undefined">
        <h3 class="text-subtitle1 q-pb-xs">Title</h3>
        <div class="version">
          <div class="text-caption text-weight-bold">Now</div>
          <div class="break-word">{{ before.title }}</div>
        </div>
        <div class="version version--new">
          <div class="text-caption text-weight-bold">Draft</div>
          <div class="break-word">{{ concept.title }}</div>
        </div>
      </div>
      <div v-if="before.description !== undefined">
        <h3 class="text-subtitle1 q-pb-xs">Description</h3>
        <div class="version">
          <div class="text-caption text-weight-bold">Now</div>
          <markdown-text :text="before.description" />
        </div>
        <div class="version version--new">
          <div class="text-caption text-weight-bold">Draft</div>
          <markdown-text :text="description" />
        </div>
      </div>
      <markdown-text v-else :text="description" />

      <p v-if="isExplained">
        This document explains the concept. Before, your documents only
        mentioned it.
      </p>
      <p v-if="concept.status === 'outside'" class="text-secondary">
        Your documents mention this concept, but do not explain it. The app
        writes a lesson only if you request it.
      </p>
      <p v-if="concept.status === 'existing'" class="text-secondary">
        The draft does not change this concept.
      </p>
    </div>

    <template v-if="requires.length">
      <q-separator />
      <div class="q-pa-md">
        <h3 class="text-subtitle1">Learn this first</h3>
        <q-list role="none">
          <q-item
            v-for="item in requires"
            :key="item.concept.id"
            clickable
            tag="button"
            type="button"
            class="full-width text-left q-px-sm requirement"
            @click="emit('select', item.concept.id)"
          >
            <q-item-section>
              <q-item-label class="break-word">
                {{ item.concept.title }}
              </q-item-label>
              <q-item-label caption>
                {{ STATUS[item.concept.status].label }}
                <template v-if="item.isNew">- New requirement</template>
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-icon :name="symRoundedChevronRight" size="sm" />
            </q-item-section>
          </q-item>
        </q-list>
      </div>
    </template>

    <template v-if="exercises.length">
      <q-separator />
      <div class="q-pa-md">
        <h3 class="text-subtitle1 q-pb-sm">Exercises from the document</h3>
        <div
          v-for="(exercise, index) in exercises"
          :key="index"
          class="q-mb-md"
        >
          <markdown-text :text="exercise.question.text" />
          <div class="text-body2 text-secondary">
            {{
              exercise.question.answer_type === "open"
                ? "Open question"
                : "Multiple choice"
            }}
            <difficulty-dots :level="exercise.difficulty" class="q-ml-sm" />
          </div>
          <reference-list
            :references="draftReferences(exercise.references, source)"
          />
        </div>
      </div>
    </template>

    <template v-if="references.length">
      <q-separator />
      <div class="q-pa-md">
        <h3 class="text-subtitle1">Sources in this document</h3>
        <reference-list :references="draftReferences(references, source)" />
      </div>
    </template>

    <template v-if="presentId !== undefined">
      <q-separator />
      <div class="q-pa-md">
        <h3 class="text-subtitle1">Sources in the subject</h3>
        <load-state :ready="!!present" :error @retry="load">
          <reference-list
            v-if="present?.references.length"
            :references="present.references"
          />
          <p v-else class="text-secondary">This concept has no sources.</p>
        </load-state>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import {
  symRoundedChevronRight,
  symRoundedClose
} from "@quasar/extras/material-symbols-rounded";

import { api } from "@/api/client";
import { useLoad } from "@/composables/load";
import { draftReferences, type DraftConceptDetails } from "@/draft";
import { STATUS, type Key } from "@/tree";

import AppIcon from "./AppIcon.vue";
import DifficultyDots from "./DifficultyDots.vue";
import LoadState from "./LoadState.vue";
import MarkdownText from "./MarkdownText.vue";
import ReferenceList from "./ReferenceList.vue";

/** The details of a concept in a draft, with the present text of a changed concept. */
const { presentId } = defineProps<
  DraftConceptDetails & {
    /** The document of the draft. */
    source: { id: number; title: string };
  }
>();
const emit = defineEmits<{ close: []; select: [id: Key] }>();

const {
  data: present,
  error,
  load
} = useLoad(() =>
  api("get", "/api/concepts/{concept_id}", {
    path: { concept_id: presentId! }
  })
);
if (presentId !== undefined) void load();
</script>

<style scoped lang="scss">
.version {
  margin-bottom: 6px;
  padding: 8px 12px;
  background: var(--raised);
  border-left: 5px solid var(--outline);

  &--new {
    background: color-mix(in srgb, var(--theme) 14%, var(--surface));
    border-color: var(--theme);
  }
}

.requirement {
  color: inherit;
  font: inherit;
  background: none;
  border: 0;
}
</style>
