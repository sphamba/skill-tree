<template>
  <section :style="color" :aria-label="concept.title">
    <concept-summary :concept :status :strengthen @close="emit('close')">
      <div v-if="status === 'locked'" class="note">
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
      <div v-else-if="canRequest" class="note">
        Your documents mention this concept, but do not explain it. Read a
        document that explains it, or let the model write the lesson and the
        exercises from its general knowledge. The model can make errors.
      </div>

      <div class="row gap-md">
        <q-btn
          v-if="strengthen"
          color="primary"
          :icon="STRENGTHEN.icon"
          label="Strengthen"
          :to="{ name: 'strengthen', params }"
        />
        <q-btn
          v-if="concept.from_sources || concept.lesson_pages"
          :color="strengthen ? undefined : 'primary'"
          :outline="strengthen"
          :icon="symRoundedMenuBook"
          label="Open the lesson"
          :to="{ name: 'lesson', params }"
        />
        <q-btn
          v-if="concept.exercises"
          outline
          :icon="status === 'completed' ? symRoundedReplay : symRoundedEditNote"
          :label="
            status === 'completed' ? 'Practice again' : 'Do the exercises'
          "
          :to="{ name: 'exercises', params }"
        />
        <q-btn
          v-if="!concept.from_sources"
          :color="canRequest ? 'primary' : undefined"
          :outline="!canRequest"
          :icon="symRoundedDescription"
          label="Read one more document"
          :to="{ name: 'references', params: { subjectId } }"
        />
        <q-btn
          v-if="canRequest"
          outline
          :loading="requesting"
          :icon="symRoundedEditNote"
          :label="
            concept.content_state === 'failed'
              ? 'Try again'
              : 'Write without a document'
          "
          @click="request"
        />
      </div>
    </concept-summary>

    <load-state :ready="!!data" :error @retry="load">
      <q-list v-if="data" role="none" class="q-mt-md">
        <template
          v-if="concept.from_sources || concept.content_state !== 'none'"
        >
          <q-separator />
          <q-expansion-item default-opened header-class="text-subtitle1">
            <template #header>
              <q-item-section>Lesson</q-item-section>
            </template>
            <p v-if="concept.lesson_pages" class="q-px-md q-pb-md">
              {{ concept.lesson_pages }} short
              {{ concept.lesson_pages === 1 ? "page" : "pages" }}
            </p>
            <p
              v-else-if="concept.content_state === 'none'"
              class="q-px-md q-pb-md"
            >
              This concept has no lesson yet.
            </p>
            <div
              v-if="concept.content_state === 'writing'"
              role="status"
              class="row no-wrap items-center q-px-md q-pb-md"
            >
              <q-spinner size="24px" class="q-mr-md" style="flex: none" />
              The model writes the content. This can take a few minutes.
            </div>
            <p
              v-else-if="concept.content_state === 'failed'"
              class="q-px-md q-pb-md text-negative lines break-word"
            >
              <q-icon :name="symRoundedWarning" size="xs" />
              The content is not complete. {{ data.lesson.error }}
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
                    {{ ANSWER_TYPES[exercise.answer_type] }}
                  </q-item-label>
                  <q-item-label caption>
                    <difficulty-dots :level="exercise.difficulty" />
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <span v-if="exercise.passed" class="text-positive">
                    <q-icon :name="symRoundedCheck" size="xs" /> Passed
                  </span>
                  <span
                    v-else-if="!exercise.last_attempt_at"
                    class="text-secondary"
                  >
                    Not done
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
              {{ concept.from_sources ? "Sources" : "Mentioned in" }}
            </h3>
            <reference-list :references="data.details.references" />
          </div>
        </template>
      </q-list>
      <div class="column items-start gap-md q-pa-md">
        <div
          v-if="concept.correcting"
          role="status"
          class="note row no-wrap items-center"
        >
          <q-spinner size="24px" class="q-mr-md" style="flex: none" />
          The model examines your report. This can take a few minutes.
        </div>
        <div v-else-if="concept.correction_error" role="alert" class="note">
          <p class="text-negative lines break-word">
            <q-icon :name="symRoundedWarning" size="sm" />
            The correction is not complete. {{ concept.correction_error }}
          </p>
          <q-btn
            outline
            :loading="reporting"
            :disable="!!noReport"
            label="Try again"
            @click="report('')"
          />
        </div>
        <q-btn
          flat
          color="secondary"
          :icon="symRoundedFlag"
          label="Report an error"
          :disable="reporting || concept.correcting || !!noReport"
          @click="askReport(REPORT, true).onOk(report)"
        />
        <p v-if="noReport && !concept.correcting" class="text-secondary">
          {{ noReport }}
        </p>
      </div>
    </load-state>
  </section>
</template>

<script setup lang="ts">
import {
  symRoundedCheck,
  symRoundedDescription,
  symRoundedEditNote,
  symRoundedFlag,
  symRoundedMenuBook,
  symRoundedReplay,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";
import { computed, ref, watch } from "vue";

import { api, notifyError, type Schemas } from "@/api/client";
import type { ThemeColor } from "@/colors";
import { useLoad } from "@/composables/load";
import { usePolling } from "@/composables/polling";
import { isOpen } from "@/ingestion";
import { ANSWER_TYPES } from "@/learning";
import { askReport } from "@/report";
import { useLibraryStore } from "@/stores/library";
import { STRENGTHEN, type ConceptStatus } from "@/tree";

import ConceptSummary from "./ConceptSummary.vue";
import DifficultyDots from "./DifficultyDots.vue";
import LoadState from "./LoadState.vue";
import ReferenceList from "./ReferenceList.vue";

/** The details of a concept, and the buttons to learn it. */
const { subjectId, concept } = defineProps<{
  subjectId: number;
  concept: Schemas["ConceptNode"];
  status: ConceptStatus;
  /** It is time to repeat the concept. */
  strengthen: boolean;
  color: ThemeColor;
  /** The required concepts that the learner did not complete. */
  missing: Schemas["ConceptNode"][];
}>();
const emit = defineEmits<{
  close: [];
  /** The app requested content or a correction for the concept. */
  requested: [];
}>();

const params = computed(() => ({ subjectId, conceptId: concept.id }));

const { data, error, load, refresh } = useLoad(async () => {
  const options = { path: { concept_id: concept.id } };
  const [details, exercises, lesson] = await Promise.all([
    api("get", "/api/concepts/{concept_id}", options),
    api("get", "/api/concepts/{concept_id}/exercises", options),
    api("get", "/api/concepts/{concept_id}/lesson", options)
  ]);
  return { details, exercises, lesson };
});
watch([() => concept.content_state, () => concept.exercises], load, {
  immediate: true
});

const canRequest = computed(
  () =>
    !concept.from_sources &&
    !concept.lesson_pages &&
    concept.content_state !== "writing"
);
const requesting = ref(false);
watch(
  () => concept,
  () => (requesting.value = false)
);

async function request() {
  requesting.value = true;
  try {
    await api("post", "/api/concepts/{concept_id}/lesson", {
      path: { concept_id: concept.id },
      body: { instruction: "" }
    });
  } catch (reason) {
    requesting.value = false;
    notifyError(reason);
  }
  emit("requested");
}

const REPORT =
  "The model compares your report with the sources, and corrects the title, the description, the icon or the required concepts if they have the error.";

const library = useLibraryStore();
const correctsExercise = computed(
  () => !!data.value?.exercises.some(({ correcting }) => correcting)
);
usePolling(refresh, () => correctsExercise.value);
/** The reason why the learner cannot report an error now. */
const noReport = computed(() => {
  if (
    library.ingestions.some(
      item => item.subject_id === subjectId && isOpen(item)
    )
  ) {
    return "This subject has an open draft. Approve or reject it before you report an error.";
  }
  return concept.content_state === "writing" || correctsExercise.value
    ? "The model works on the lesson or the exercises. You can report an error when this work is complete."
    : undefined;
});
const reporting = ref(false);

async function report(text: string) {
  reporting.value = true;
  try {
    await api("post", "/api/concepts/{concept_id}/report", {
      path: { concept_id: concept.id },
      body: { text }
    });
  } catch (reason) {
    notifyError(reason);
  }
  reporting.value = false;
  emit("requested");
}
</script>

<style scoped lang="scss">
.note {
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
