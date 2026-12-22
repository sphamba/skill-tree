<template>
  <div class="column no-wrap gap-lg">
    <header class="row no-wrap items-center">
      <app-icon
        v-if="$q.screen.gt.sm"
        :item="subject"
        :style="subjectColor(subject)"
        size="64px"
        class="q-mr-md"
        :data-share="`subject-${subject.id}-icon`"
      />
      <div class="col">
        <h2 v-if="$q.screen.gt.sm" class="text-h4 break-word">
          <span class="share-title" :data-share="`subject-${subject.id}-title`">
            {{ subject.title }}
          </span>
        </h2>
        <div class="break-word">{{ subject.description }}</div>
      </div>
      <q-btn
        flat
        round
        color="secondary"
        :icon="symRoundedEdit"
        aria-label="Edit the subject"
        @click="edit(subject)"
      />
      <q-btn
        flat
        round
        color="secondary"
        :icon="symRoundedDelete"
        aria-label="Delete the subject"
        @click="remove(subject)"
      />
    </header>

    <div v-if="progress.concepts || ingestion" class="row items-start gap-md">
      <q-btn
        v-if="next"
        color="primary"
        class="break-word"
        :icon="symRoundedPlayArrow"
        :label="`Continue: ${next.title}`"
        :to="{
          name: 'lesson',
          params: { subjectId: subject.id, conceptId: next.id }
        }"
      />
      <div v-if="toStrengthen[0]" class="column">
        <q-btn
          :color="next ? undefined : 'primary'"
          :outline="!!next"
          class="break-word"
          :icon="STRENGTHEN.icon"
          :label="`Strengthen: ${toStrengthen[0].title}`"
          :to="{
            name: 'strengthen',
            params: { subjectId: subject.id, conceptId: toStrengthen[0].id }
          }"
        />
        <span class="text-body2 text-secondary text-center q-mt-xs">
          {{ plural(toStrengthen.length, "concept") }} to strengthen
        </span>
      </div>
      <q-btn
        v-if="progress.concepts"
        outline
        :icon="symRoundedAccountTree"
        label="Skill tree"
        :to="{ name: 'tree', params: { subjectId: subject.id } }"
      />
      <q-btn
        outline
        :icon="symRoundedLibraryBooks"
        label="References"
        :to="references"
      />
      <ingestion-status
        v-if="ingestion"
        :key="ingestion.id"
        :ingestion
        :class="{ 'order-first': !progress.concepts }"
      />
    </div>

    <template v-if="progress.concepts">
      <div v-if="error" class="text-negative" role="alert">
        {{ error }}
        <q-btn flat label="Try again" @click="load" />
      </div>
      <div
        v-if="progress.completed === progress.concepts"
        class="text-positive text-weight-medium"
      >
        <q-icon :name="symRoundedCheck" size="sm" />
        You completed all concepts of this subject.
      </div>

      <section>
        <h3 class="text-h6 q-mb-sm">
          Themes: {{ progress.completed }} of {{ progress.concepts }} concepts
          completed
        </h3>
        <ul class="themes q-pa-none q-ma-none">
          <li
            v-for="(theme, position) in subject.themes"
            :key="theme.id"
            class="items-center q-py-sm"
            :style="themeColor(position)"
          >
            <span class="text-theme text-weight-medium break-word">
              {{ theme.title }}
            </span>
            <q-linear-progress
              :value="
                theme.concepts ? theme.concepts_completed / theme.concepts : 0
              "
              :aria-label="theme.title"
            />
            <span class="text-body2 text-right">
              {{ theme.concepts_completed }} of {{ theme.concepts }}
            </span>
          </li>
        </ul>
      </section>
    </template>

    <section v-else>
      <h3 class="text-h6 q-mb-sm">This subject has no concepts yet</h3>
      <p v-if="ingestion">
        The app finds the concepts in your document and makes a draft. Approve
        the draft, then you can start to learn.
      </p>
      <template v-else>
        <p>
          Select a document. The app reads it and proposes the themes and
          concepts of the subject.
        </p>
        <q-btn
          color="primary"
          :icon="symRoundedDescription"
          label="Select a document"
          :to="references"
        />
      </template>
    </section>

    <section v-if="documents.length">
      <h3 class="text-h6 q-mb-sm">Documents</h3>
      <ul class="q-pa-none q-ma-none row gap-md">
        <li
          v-for="source in documents"
          :key="source.id"
          class="row no-wrap items-center"
        >
          <q-icon :name="symRoundedDescription" size="xs" class="q-mr-sm" />
          <span class="col break-word">{{ source.title }}</span>
        </li>
      </ul>
    </section>
  </div>
</template>

<script setup lang="ts">
import {
  symRoundedAccountTree,
  symRoundedCheck,
  symRoundedDelete,
  symRoundedDescription,
  symRoundedEdit,
  symRoundedLibraryBooks,
  symRoundedPlayArrow
} from "@quasar/extras/material-symbols-rounded";
import { computed, onMounted } from "vue";

import { api, type Schemas } from "@/api/client";
import { useLoad } from "@/composables/load";
import { useSubjectActions } from "@/composables/subject";
import { currentIngestion } from "@/ingestion";
import { conceptsToStrengthen, nextConcept, subjectProgress } from "@/learning";
import { useLibraryStore } from "@/stores/library";
import { plural } from "@/text";
import { STRENGTHEN } from "@/tree";

import { subjectColor, themeColor } from "@/colors";
import AppIcon from "./AppIcon.vue";
import IngestionStatus from "./IngestionStatus.vue";

const { subject } = defineProps<{ subject: Schemas["SubjectProgress"] }>();

const library = useLibraryStore();
const { edit, remove } = useSubjectActions();
const progress = computed(() => subjectProgress(subject));
const ingestion = computed(() =>
  currentIngestion(library.ingestions, subject.id)
);
const documents = computed(() =>
  library.sources.filter(({ id }) => subject.source_ids.includes(id))
);
const references = computed(() => ({
  name: "references",
  params: { subjectId: subject.id }
}));

const {
  data: tree,
  error,
  load
} = useLoad(() =>
  api("get", "/api/subjects/{subject_id}/tree", {
    path: { subject_id: subject.id }
  })
);
const next = computed(() => tree.value && nextConcept(tree.value));
const toStrengthen = computed(() =>
  tree.value ? conceptsToStrengthen(tree.value) : []
);
onMounted(load);
</script>

<style scoped lang="scss">
.themes {
  display: grid;
  grid-template-columns: 50% 1fr auto;
  column-gap: 16px;

  @media (min-width: $breakpoint-md-min) {
    grid-template-columns: 33% 1fr auto;
  }

  li {
    display: grid;
    grid-template-columns: subgrid;
    grid-column: 1 / -1;
  }
}
</style>
