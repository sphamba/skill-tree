<template>
  <section class="column no-wrap gap-lg">
    <div>
      <h2 ref="title" tabindex="-1" class="text-h4">
        {{ results.passed }} of {{ results.exercises.length }} answers are
        correct
      </h2>
      <q-linear-progress
        class="q-my-md"
        :value="results.passed / results.exercises.length"
        aria-label="Correct answers"
      />
      <p>Score of your first answers: {{ results.firstScore }}%</p>
    </div>

    <ol class="q-pa-none q-ma-none">
      <li
        v-for="{ exercise, state, tries } in results.exercises"
        :key="exercise.id"
        class="row no-wrap gap-md q-py-md"
      >
        <q-icon
          :name="states[state].icon"
          :class="states[state].color"
          size="sm"
        />
        <div class="col">
          <markdown-text :text="exercise.text" />
          <div class="text-body2" :class="states[state].color">
            {{ states[state].label }}
            <template v-if="tries > 1">after {{ tries }} tries</template>
          </div>
        </div>
      </li>
    </ol>

    <load-state :ready="!!tree" :error @retry="load">
      <div>
        <p
          class="text-subtitle1"
          :class="{ 'text-positive': concept?.completed }"
        >
          <template v-if="concept?.completed">
            <q-icon :name="symRoundedCheck" size="sm" />
            You completed the concept “{{ concept.title }}”.
          </template>
          <template v-else>
            To complete this concept, give a correct answer to each exercise.
          </template>
        </p>
        <div class="row gap-md">
          <q-btn
            :outline="concept?.completed"
            :color="concept?.completed ? undefined : 'primary'"
            :icon="symRoundedReplay"
            :label="concept?.completed ? 'Practice again' : 'Try again'"
            @click="emit('restart')"
          />
          <q-btn
            v-if="next"
            class="break-word"
            :outline="!concept?.completed"
            :color="concept?.completed ? 'primary' : undefined"
            :icon="symRoundedPlayArrow"
            :label="`Next concept: ${next.title}`"
            :to="{ name: 'lesson', params: { subjectId, conceptId: next.id } }"
          />
          <q-btn
            outline
            :icon="symRoundedAccountTree"
            label="Skill tree"
            :to="{ name: 'tree', params: { subjectId, conceptId } }"
          />
        </div>
      </div>
    </load-state>
  </section>
</template>

<script setup lang="ts">
import {
  symRoundedAccountTree,
  symRoundedCheck,
  symRoundedPlayArrow,
  symRoundedRadioButtonUnchecked,
  symRoundedReplay
} from "@quasar/extras/material-symbols-rounded";
import { computed, onMounted, useTemplateRef } from "vue";

import { api } from "@/api/client";
import { useLoad } from "@/composables/load";
import { availableConcepts } from "@/learning";
import { sessionResults, type ExerciseState, type Session } from "@/session";

import LoadState from "./LoadState.vue";
import MarkdownText from "./MarkdownText.vue";

/** The results of a session, and what the learner can do next. */
const { subjectId, conceptId, session } = defineProps<{
  subjectId: number;
  conceptId: number;
  session: Session;
}>();
const emit = defineEmits<{ restart: [] }>();

const states: Record<
  ExerciseState,
  { label: string; icon: string; color: string }
> = {
  passed: { label: "Correct", icon: symRoundedCheck, color: "text-positive" },
  failed: {
    label: "Not correct yet",
    icon: symRoundedReplay,
    color: "text-negative"
  },
  open: {
    label: "Not done",
    icon: symRoundedRadioButtonUnchecked,
    color: "text-secondary"
  }
};

const results = computed(() => sessionResults(session));

const {
  data: tree,
  error,
  load
} = useLoad(() =>
  api("get", "/api/subjects/{subject_id}/tree", {
    path: { subject_id: subjectId }
  })
);
void load();
const concept = computed(() =>
  tree.value?.concepts.find(({ id }) => id === conceptId)
);
const next = computed(
  () =>
    tree.value &&
    availableConcepts(tree.value).find(({ id }) => id !== conceptId)
);

const title = useTemplateRef("title");
onMounted(() => title.value?.focus());
</script>

<style scoped lang="scss">
li {
  border-top: 1px solid var(--line);
}
</style>
