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
            {{
              !strengthen
                ? `You completed the concept “${concept.title}”.`
                : results.exercises.some(({ state }) => state === "failed")
                  ? `The concept “${concept.title}” stays completed, but it comes back sooner.`
                  : `You strengthened the concept “${concept.title}”.`
            }}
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
            :icon="next.icon"
            :label="next.label"
            :to="next.to"
          />
          <q-btn
            v-if="strengthen"
            outline
            :icon="symRoundedMenuBook"
            label="Open the lesson"
            :to="{ name: 'lesson', params: { subjectId, conceptId } }"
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
  symRoundedMenuBook,
  symRoundedPlayArrow,
  symRoundedRadioButtonUnchecked,
  symRoundedReplay
} from "@quasar/extras/material-symbols-rounded";
import { computed, onMounted, useTemplateRef } from "vue";

import { api } from "@/api/client";
import { useLoad } from "@/composables/load";
import { availableConcepts, conceptsToStrengthen } from "@/learning";
import { sessionResults, type ExerciseState, type Session } from "@/session";
import { STRENGTHEN } from "@/tree";

import LoadState from "./LoadState.vue";
import MarkdownText from "./MarkdownText.vue";

/** The results of a session, and what the learner can do next. */
const { subjectId, conceptId, session, strengthen } = defineProps<{
  subjectId: number;
  conceptId: number;
  session: Session;
  /** The session repeated a completed concept. */
  strengthen: boolean;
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
const next = computed(() => {
  if (!tree.value) return undefined;
  const isOther = ({ id }: { id: number }) => id !== conceptId;
  const due = strengthen && conceptsToStrengthen(tree.value).find(isOther);
  if (due) {
    return {
      icon: STRENGTHEN.icon,
      label: `Strengthen: ${due.title}`,
      to: { name: "strengthen", params: { subjectId, conceptId: due.id } }
    };
  }
  const concept = availableConcepts(tree.value).find(isOther);
  return (
    concept && {
      icon: symRoundedPlayArrow,
      label: `Next concept: ${concept.title}`,
      to: { name: "lesson", params: { subjectId, conceptId: concept.id } }
    }
  );
});

const title = useTemplateRef("title");
onMounted(() => title.value?.focus());
</script>

<style scoped lang="scss">
li {
  border-top: 1px solid var(--line);
}
</style>
