<template>
  <section class="column no-wrap gap-lg">
    <div
      v-if="finished"
      role="status"
      class="column items-center text-center"
      :style="finished.color"
    >
      <app-icon :item="finished" size="112px" class="finished" />
      <p class="text-h5 q-mt-lg break-word finished-text">
        You completed the {{ finished.kind }} “{{ finished.title }}”.
      </p>
    </div>
    <div>
      <h2 ref="title" tabindex="-1" class="text-h4">
        <span class="count-up" :style="{ '--to': results.passed }">{{
          results.passed
        }}</span>
        of {{ results.exercises.length }} answers are correct
      </h2>
      <q-linear-progress
        class="q-my-md grow"
        :value="results.passed / results.exercises.length"
        aria-label="Correct answers"
      />
      <p>
        Score of your first answers:
        <span class="count-up" :style="{ '--to': results.firstScore }">{{
          results.firstScore
        }}</span
        >%
      </p>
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
          :class="{ 'text-positive completed': concept?.completed }"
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
            v-if="next && !isUnseen"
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
            :outline="!isUnseen"
            :color="isUnseen ? 'primary' : undefined"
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
import { subjectColor, themeColor } from "@/colors";
import { useLoad } from "@/composables/load";
import { availableConcepts, conceptsToStrengthen, isCounted } from "@/learning";
import { sessionResults, type ExerciseState, type Session } from "@/session";
import { useLibraryStore } from "@/stores/library";
import { STRENGTHEN } from "@/tree";

import AppIcon from "./AppIcon.vue";
import LoadState from "./LoadState.vue";
import MarkdownText from "./MarkdownText.vue";

/** The results of a session, and what the learner can do next. */
const { subjectId, conceptId, session, strengthen, wasCompleted } =
  defineProps<{
    subjectId: number;
    conceptId: number;
    session: Session;
    /** The session repeated a completed concept. */
    strengthen: boolean;
    /** Before the session. */
    wasCompleted: boolean;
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

const library = useLibraryStore();
const {
  data: tree,
  error,
  load
} = useLoad(async () => {
  const [result] = await Promise.all([
    api("get", "/api/subjects/{subject_id}/tree", {
      path: { subject_id: subjectId }
    }),
    library.data ? undefined : library.load()
  ]);
  return result;
});
void load();
const concept = computed(() =>
  tree.value?.concepts.find(({ id }) => id === conceptId)
);
/** The tree did not show the completion yet. */
const isUnseen = computed(
  () =>
    !strengthen &&
    !!concept.value?.completed &&
    library.trees.get(subjectId)?.concepts.find(({ id }) => id === conceptId)
      ?.completed === false
);
/** The theme or the subject that this session completed. */
const finished = computed(() => {
  if (!tree.value || !concept.value?.completed || wasCompleted) {
    return undefined;
  }
  const { themes, concepts } = tree.value;
  const open = concepts.filter(item => isCounted(item) && !item.completed);
  const subject = library.subjects.find(({ id }) => id === subjectId);
  if (subject && !open.length) {
    return { ...subject, kind: "subject", color: subjectColor(subject) };
  }
  const { theme_id } = concept.value;
  if (open.some(item => item.theme_id === theme_id)) return undefined;
  const position = themes.findIndex(({ id }) => id === theme_id);
  return {
    ...themes[position]!,
    kind: "theme",
    color: themeColor(position)
  };
});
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
.completed {
  animation: jump var(--move-time);
}

.grow :deep(.q-linear-progress__model) {
  animation: grow var(--celebrate-time) var(--spring-soft);
}

@keyframes grow {
  from {
    transform: scale3d(0, 1, 1);
  }
}

.finished {
  margin-top: 24px;
  position: relative;
  color: var(--on-theme);
  background: var(--theme);
  animation: pop 0.6s var(--spring) backwards;

  :deep(.drawing) {
    --drawing-text: var(--on-theme);
    --drawing-line: var(--on-theme);
    --drawing-theme: var(--on-theme);
    --drawing-accent: var(--on-theme);
    --drawing-background: var(--theme);
  }

  &::after {
    position: absolute;
    border: 6px solid var(--theme);
    border-radius: 50%;
    opacity: 0;
    animation: ring 0.7s 0.2s ease-out;
    content: "";
    inset: 0;
    pointer-events: none;
  }
}

.finished-text {
  animation: rise var(--move-time) 0.45s var(--spring) backwards;
}

@keyframes ring {
  from {
    opacity: 0.9;
  }

  to {
    scale: 1.6;
    opacity: 0;
  }
}

li {
  border-top: 1px solid var(--line);
}
</style>
