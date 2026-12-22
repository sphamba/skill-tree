<template>
  <section :class="color" :aria-label="concept.title">
    <header class="row no-wrap items-start q-pa-md">
      <app-icon
        :item="concept"
        size="60px"
        :class="{ 'q-avatar--outlined': status !== 'completed' }"
        class="panel-icon"
      />
      <div class="col q-ml-md">
        <h2 class="text-h5 break-word">{{ concept.title }}</h2>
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

      <p v-if="status === 'outside'" class="note">
        Your documents mention this concept, but do not explain it. Thus, it has
        no lesson and no exercises. Read a document that explains it.
      </p>
      <div v-else-if="status === 'locked'" class="note">
        Learn this first:
        <ul>
          <li v-for="item in missing" :key="item.id">
            <router-link
              :to="{ name: 'tree', params: { subjectId, conceptId: item.id } }"
            >
              {{ item.title }}
            </router-link>
          </li>
        </ul>
      </div>

      <div class="row gap-md">
        <q-btn
          v-if="status === 'outside'"
          color="primary"
          :icon="symRoundedDescription"
          label="Read one more document"
          :to="{ name: 'references', params: { subjectId } }"
        />
        <template v-else>
          <q-btn
            color="primary"
            :icon="symRoundedMenuBook"
            label="Open the lesson"
            :to="{ name: 'lesson', params }"
          />
          <q-btn
            v-if="concept.exercises"
            outline
            :icon="
              status === 'completed' ? symRoundedReplay : symRoundedEditNote
            "
            :label="
              status === 'completed' ? 'Practice again' : 'Do the exercises'
            "
            :to="{ name: 'exercises', params }"
          />
        </template>
      </div>
    </div>

    <load-state :ready="!!data" :error @retry="load">
      <q-list v-if="data" class="q-mt-md">
        <template v-if="status !== 'outside'">
          <q-separator />
          <q-expansion-item default-opened header-class="text-subtitle1">
            <template #header>
              <q-item-section>Lesson</q-item-section>
            </template>
            <p class="q-px-md q-pb-md">
              <template v-if="data.lesson">
                {{ data.lesson.pages.length }} short
                {{ data.lesson.pages.length === 1 ? "page" : "pages" }}
              </template>
              <template v-else>This concept has no lesson yet.</template>
            </p>
          </q-expansion-item>
          <q-separator />
          <q-expansion-item default-opened header-class="text-subtitle1">
            <template #header>
              <q-item-section>
                {{
                  data.exercises.length
                    ? `Exercises: ${concept.exercises_passed} of ${concept.exercises} passed`
                    : "Exercises"
                }}
              </q-item-section>
            </template>
            <p v-if="!data.exercises.length" class="q-px-md q-pb-md">
              This concept has no exercises yet.
            </p>
            <q-list v-else class="q-pb-sm">
              <q-item v-for="exercise in data.exercises" :key="exercise.id">
                <q-item-section>
                  <q-item-label>
                    {{
                      exercise.answer_type === "open"
                        ? "Open question"
                        : "Multiple choice"
                    }}
                  </q-item-label>
                  <q-item-label caption>
                    Difficulty {{ exercise.difficulty }} of 5
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <span
                    v-if="exercise.last_score === null"
                    class="text-secondary"
                  >
                    Not done
                  </span>
                  <span
                    v-else-if="isPassed(exercise.last_score)"
                    class="text-positive"
                  >
                    <q-icon :name="symRoundedCheck" size="xs" /> Passed
                  </span>
                  <span v-else class="text-negative">
                    <q-icon :name="symRoundedReplay" size="xs" /> Not passed
                  </span>
                </q-item-section>
              </q-item>
            </q-list>
          </q-expansion-item>
        </template>
        <template v-if="data.details.references.length">
          <q-separator />
          <div class="q-pa-md">
            <h3 class="text-subtitle1">
              {{ status === "outside" ? "Mentioned in" : "Sources" }}
            </h3>
            <reference-list :references="data.details.references" />
          </div>
        </template>
      </q-list>
    </load-state>
  </section>
</template>

<script setup lang="ts">
import {
  symRoundedCheck,
  symRoundedClose,
  symRoundedDescription,
  symRoundedEditNote,
  symRoundedMenuBook,
  symRoundedReplay
} from "@quasar/extras/material-symbols-rounded";
import { computed, onMounted } from "vue";

import { api, ApiError, type Schemas } from "@/api/client";
import { useLoad } from "@/composables/load";
import { isPassed } from "@/session";
import { STATUS, type ConceptStatus } from "@/tree";

import AppIcon from "./AppIcon.vue";
import LoadState from "./LoadState.vue";
import MarkdownText from "./MarkdownText.vue";
import ReferenceList from "./ReferenceList.vue";

/** The details of a concept, and the buttons to learn it. */
const { subjectId, concept } = defineProps<{
  subjectId: number;
  concept: Schemas["ConceptNode"];
  status: ConceptStatus;
  /** The color class of the theme. */
  color: string;
  /** The required concepts that the learner did not complete. */
  missing: Schemas["ConceptNode"][];
}>();
const emit = defineEmits<{ close: [] }>();

const params = computed(() => ({ subjectId, conceptId: concept.id }));

const { data, error, load } = useLoad(async () => {
  const options = { path: { concept_id: concept.id } };
  const [details, exercises, lesson] = await Promise.all([
    api("get", "/api/concepts/{concept_id}", options),
    api("get", "/api/concepts/{concept_id}/exercises", options),
    api("get", "/api/concepts/{concept_id}/lesson", options).catch(reason => {
      if (reason instanceof ApiError && reason.status === 404) return undefined;
      throw reason;
    })
  ]);
  return { details, exercises, lesson };
});
onMounted(load);
</script>

<style scoped lang="scss">
.panel-icon.q-avatar--outlined {
  color: var(--theme-text);
}

.note {
  margin: 0;
  padding: 10px 14px;
  background: var(--raised);
  border-radius: $generic-border-radius;

  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  a {
    display: flex;
    align-items: center;
    min-height: 44px;
    color: inherit;
    font-weight: 600;
  }
}
</style>
