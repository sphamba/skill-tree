<template>
  <q-page
    :style="theme"
    :style-fn="offset => pageStyle(offset + keyboardHeight)"
  >
    <app-header
      :title="concept?.title ?? 'Exercises'"
      :icon="concept"
      :subtitle
      :back="{ name: 'tree', params: { subjectId, conceptId } }"
      back-label="Back to the skill tree"
    >
      <q-btn
        v-if="exercise && (result || !isFirst)"
        flat
        :disable="busy"
        label="Finish"
        @click="finish"
      />
    </app-header>

    <page-content ref="content">
      <load-state :ready="!!session" :error="error" @retry="start">
        <div v-if="!session!.exercises.length" class="q-pa-xl text-center">
          <div v-if="correcting" role="status">
            <q-spinner size="40px" class="q-mb-md" />
            <h2 class="text-h5 q-mb-md">The model examines your report</h2>
            <p class="q-mb-md">
              The exercise comes back here when the model is ready.
            </p>
          </div>
          <h2 v-else class="text-h5 q-mb-md">
            This concept has no exercises yet
          </h2>
          <q-btn
            outline
            :icon="symRoundedAccountTree"
            label="Skill tree"
            :to="{ name: 'tree', params: { subjectId, conceptId } }"
          />
        </div>

        <div v-else-if="!exercise" class="content q-py-lg">
          <div
            v-if="correcting"
            role="status"
            class="note row no-wrap items-center q-mb-lg"
          >
            <q-spinner size="24px" class="q-mr-md" style="flex: none" />
            The model examines your report. When it is ready, you can try the
            exercise again.
          </div>
          <exercise-results
            :subject-id
            :concept-id
            :session="session!"
            :strengthen
            :was-completed
            @restart="start"
          />
        </div>

        <div v-else class="content q-pt-sm q-pb-lg">
          <exercise-steps class="q-mb-md" :states :present="position" />
          <missing-concepts
            v-if="missing.length && isFirst"
            class="q-mb-md"
            :subject-id
            :concepts="missing"
          />
          <div class="row items-center q-mb-sm text-secondary text-body2">
            <difficulty-dots :level="exercise.difficulty" />
            <span class="q-ml-sm" aria-hidden="true"
              >Difficulty {{ exercise.difficulty }} of 5</span
            >
            <q-btn
              v-if="!result"
              flat
              class="q-ml-auto"
              :disable="busy"
              :icon="symRoundedFlag"
              label="Report an error"
              @click="report"
            />
          </div>
          <p
            v-if="exercise.correction_error"
            class="note text-negative lines break-word"
          >
            <q-icon :name="symRoundedWarning" size="sm" />
            The model did not correct this exercise. To try again, report the
            error again. {{ exercise.correction_error }}
          </p>
          <div
            ref="question"
            tabindex="-1"
            role="heading"
            aria-level="2"
            class="question q-mb-md"
          >
            <markdown-text :text="exercise.text" />
          </div>
          <exercise-choices
            v-if="exercise.answer_type === 'multiple_choice'"
            :key="tryKey"
            v-model="answer.selected"
            :choices="exercise.choices"
            :solution="
              result?.solution.answer_type === 'multiple_choice'
                ? result.solution.choices
                : undefined
            "
            :disable="busy"
          />
          <calculation-answer
            v-else-if="exercise.answer_type === 'calculation'"
            :key="tryKey"
            v-model:text="answer.text"
            v-model:strokes="answer.strokes"
            :exercise
            :solution="
              result?.solution.answer_type === 'calculation'
                ? result.solution
                : undefined
            "
            :solved="!!result && isPassed(result.score)"
            :disable="busy"
          />
          <open-answer
            v-else
            :key="tryKey"
            v-model:text="answer.text"
            v-model:strokes="answer.strokes"
            :question="exercise.text"
            :reference-answer="
              result?.solution.answer_type === 'open'
                ? result.solution.reference_answer
                : undefined
            "
            :disable="busy"
          />
        </div>
      </load-state>
    </page-content>

    <teleport v-if="exercise" :to="content?.$el" :disabled="!isLow">
      <q-footer ref="footer" :style="{ marginBottom: `${keyboardHeight}px` }">
        <div class="content q-py-md">
          <div aria-live="polite">
            <exercise-feedback
              v-if="result"
              :result
              :confidence="answer.confidence"
              :dont-know
              @report="report"
            />
          </div>
          <div v-if="sendError" role="alert" class="text-negative q-mb-sm">
            <q-icon :name="symRoundedWarning" size="sm" />
            {{ sendError }}
          </div>
          <div v-if="!result" class="relative-position">
            <div :class="{ invisible: waiting }">
              <div class="row justify-between text-subtitle1 non-selectable">
                <span>How sure are you?</span>
                <span aria-hidden="true">{{ answer.confidence }}%</span>
              </div>
              <div class="q-px-md">
                <q-slider
                  v-model="answer.confidence"
                  :min="0"
                  :max="100"
                  :step="10"
                  thumb-size="30px"
                  track-size="10px"
                  :disable="busy"
                  :label-value="`${answer.confidence}%`"
                  aria-label="How sure are you?"
                />
              </div>
              <div class="row no-wrap gap-md q-mt-sm">
                <q-btn
                  outline
                  class="q-px-md"
                  :disable="busy"
                  label="I don’t know"
                  @click="send(true)"
                />
                <q-btn
                  ref="check"
                  color="primary"
                  class="col q-px-sm"
                  :disable="busy || !hasAnswer"
                  label="Check the answer"
                  @click="send(false)"
                />
              </div>
            </div>
            <div
              role="status"
              class="absolute-full row flex-center no-pointer-events"
            >
              <template v-if="waiting">
                <q-spinner size="28px" class="q-mr-md" />
                {{ waiting }}
              </template>
            </div>
          </div>
          <q-btn
            v-else
            ref="continue"
            color="primary"
            class="full-width"
            :icon-right="symRoundedArrowForward"
            :label="nextLabel"
            :loading="busy"
            @click="next"
          />
        </div>
      </q-footer>
    </teleport>
  </q-page>
</template>

<script setup lang="ts">
import {
  symRoundedAccountTree,
  symRoundedArrowForward,
  symRoundedFlag,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";
import { Notify, useQuasar, type QBtn, type QFooter } from "quasar";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  useTemplateRef,
  watch
} from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate } from "vue-router";

import {
  api,
  ApiError,
  errorMessage,
  notifyError,
  type Schemas
} from "@/api/client";
import { themeColor } from "@/colors";
import AppHeader from "@/components/AppHeader.vue";
import CalculationAnswer from "@/components/CalculationAnswer.vue";
import DifficultyDots from "@/components/DifficultyDots.vue";
import ExerciseChoices from "@/components/ExerciseChoices.vue";
import ExerciseFeedback from "@/components/ExerciseFeedback.vue";
import ExerciseResults from "@/components/ExerciseResults.vue";
import ExerciseSteps from "@/components/ExerciseSteps.vue";
import LoadState from "@/components/LoadState.vue";
import MarkdownText from "@/components/MarkdownText.vue";
import MissingConcepts from "@/components/MissingConcepts.vue";
import OpenAnswer from "@/components/OpenAnswer.vue";
import PageContent, { pageStyle } from "@/components/PageContent.vue";
import { useKeyboardHeight } from "@/composables/keyboard";
import { useLoad } from "@/composables/load";
import { usePolling } from "@/composables/polling";
import { drawingImage, type Stroke } from "@/drawing";
import { missingConcepts } from "@/learning";
import { isReduced, longMove, slidePage } from "@/motion";
import { askReport } from "@/report";
import {
  addExercises,
  exerciseState,
  isPassed,
  recordScore,
  removeExercise,
  startSession,
  startStrengthening,
  updateExercise,
  type Session
} from "@/session";
import { useLibraryStore } from "@/stores/library";

const {
  subjectId,
  conceptId,
  strengthen = false
} = defineProps<{
  subjectId: number;
  conceptId: number;
  /** A short session, to repeat a completed concept. */
  strengthen?: boolean;
}>();

const loadExercises = () =>
  api("get", "/api/concepts/{concept_id}/exercises", {
    path: { concept_id: conceptId }
  });

const { data, error, load, refresh } = useLoad(async () => {
  const [tree, exercises] = await Promise.all([
    api("get", "/api/subjects/{subject_id}/tree", {
      path: { subject_id: subjectId }
    }),
    loadExercises()
  ]);
  return { tree, exercises };
});

const library = useLibraryStore();
const tree = computed(() => data.value?.tree ?? library.trees.get(subjectId));
const concept = computed(() =>
  tree.value?.concepts.find(({ id }) => id === conceptId)
);
const theme = computed(() =>
  themeColor(
    Math.max(
      0,
      tree.value?.themes.findIndex(
        ({ id }) => id === concept.value?.theme_id
      ) ?? 0
    )
  )
);
const missing = computed(() =>
  concept.value ? missingConcepts(tree.value!, concept.value) : []
);

const correcting = computed(
  () => !!data.value?.exercises.some(item => item.correcting)
);
usePolling(refresh, () => correcting.value);

type Exercise = Schemas["ExerciseRead"];
/** At the start of the session. */
const wasCompleted = ref(false);
const session = shallowRef<Session>();
const exercise = computed(() => session.value?.queue[0]);
const isFirst = computed(
  () => !Object.keys(session.value?.scores ?? {}).length
);
const position = computed(
  () =>
    session.value?.exercises.findIndex(({ id }) => id === exercise.value?.id) ??
    -1
);
const subtitle = computed(() => {
  if (!session.value?.exercises.length) return "";
  if (!exercise.value) return "Results";
  const { exercises } = session.value;
  const text = `Exercise ${position.value + 1} of ${exercises.length}`;
  return exerciseState(session.value, exercise.value) === "failed"
    ? `${text}, new try`
    : text;
});

const emptyAnswer = () => ({
  selected: [] as number[],
  text: "",
  strokes: [] as Stroke[],
  confidence: 100
});
const answer = ref(emptyAnswer());
const isStarted = computed(
  () =>
    !!answer.value.selected.length ||
    !!answer.value.text.trim() ||
    !!answer.value.strokes.length
);
/** A drawing of a calculation counts only after the learner confirms its text. */
const hasAnswer = computed(() =>
  exercise.value?.answer_type === "calculation"
    ? !!answer.value.text.trim()
    : isStarted.value
);

const result = shallowRef<Schemas["AttemptResult"]>();
/** The checked answer already counts, before the learner continues. */
const states = computed(() => {
  const { exercises } = session.value!;
  const checked =
    result.value && exercise.value
      ? recordScore(session.value!, result.value.score)
      : session.value!;
  return exercises.map(item => exerciseState(checked, item));
});
const dontKnow = ref(false);
const busy = ref(false);
const waiting = computed(() => {
  if (!busy.value || dontKnow.value || result.value) return undefined;
  return {
    open: "The model reads your answer",
    calculation: "The app checks your answer",
    multiple_choice: undefined
  }[exercise.value!.answer_type];
});
const sendError = ref<string>();
watch(
  () => answer.value.text,
  () => (sendError.value = undefined)
);
let closed = false;
/** Changes for each try, so that the answer components start again. */
const tryKey = ref(0);

const $q = useQuasar();
/** The footer must not fill a low screen, for example in landscape or above a keyboard. */
const isLow = computed(() => $q.screen.height <= 420);
const content = useTemplateRef("content");
const question = useTemplateRef("question");
const checkButton = useTemplateRef<QBtn>("check");
const continueButton = useTemplateRef<QBtn>("continue");
const footer = useTemplateRef<QFooter>("footer");
const keyboardHeight = useKeyboardHeight();

function reset() {
  answer.value = emptyAnswer();
  result.value = undefined;
  sendError.value = undefined;
  tryKey.value++;
}

async function start() {
  session.value = undefined;
  reset();
  await load();
  if (data.value && !error.value) {
    wasCompleted.value = !!concept.value?.completed;
    if (!library.trees.has(subjectId)) {
      library.trees.set(subjectId, data.value.tree);
    }
    session.value = (strengthen ? startStrengthening : startSession)(
      data.value.exercises
    );
    await nextTick();
    // The drawing area scrolls into view, but the learner reads the question first.
    content.value?.scrollTo(0);
  }
}
void start();

/** The present variant of an exercise, for its next try. */
const loadVariant = async (id: number) =>
  (await loadExercises()).find(item => item.id === id);

async function send(unknown: boolean) {
  const asked = exercise.value;
  if (!asked || busy.value) return;
  busy.value = true;
  dontKnow.value = unknown;
  sendError.value = undefined;
  try {
    const { selected, text, strokes, confidence } = answer.value;
    const given = selected.length
      ? { selected_choices: selected }
      : {
          text: text.trim() || null,
          drawing:
            strokes.length && asked.answer_type === "open"
              ? drawingImage(strokes)
              : null
        };
    const seen = { variant: asked.variant, attempts: asked.attempts };
    result.value = await api("post", "/api/exercises/{exercise_id}/attempts", {
      path: { exercise_id: asked.id },
      body: unknown
        ? { ...seen, dont_know: true, confidence: 1 }
        : {
            ...seen,
            ...given,
            dont_know: false,
            confidence: confidence / 100
          }
    });
    if (isPassed(result.value.score) && !wasCompleted.value) {
      const before = library.practiced.get(subjectId) ?? [];
      library.practiced.set(subjectId, [...before, conceptId]);
    }
  } catch (attemptReason) {
    let reason = attemptReason;
    if (!closed && reason instanceof ApiError && reason.status === 409) {
      notifyError(reason);
      try {
        const variant = await loadVariant(asked.id);
        await slidePage(1, () => {
          if (variant && session.value) {
            session.value = updateExercise(session.value, variant);
          }
          return showQuestion();
        });
        return;
      } catch (loadReason) {
        reason = loadReason;
      }
    }
    sendError.value = `The app did not check your answer. ${errorMessage(reason)}`;
    if (closed) notifyError(new ApiError(sendError.value));
  } finally {
    busy.value = false;
  }
  const height = footer.value?.$el.offsetHeight;
  await nextTick();
  (continueButton.value ?? checkButton.value)?.$el.focus();
  const element: HTMLElement | undefined = footer.value?.$el;
  if (height && element && !isReduced()) {
    const distance = Math.max(0, element.offsetHeight - height);
    element.animate(
      [{ transform: `translateY(${distance}px)` }, { transform: "none" }],
      {
        ...longMove(),
        easing: "cubic-bezier(0.2, 0.7, 0.3, 1)",
        // The feedback opens after a wrong choice shakes.
        delay: result.value && !isPassed(result.value.score) ? 200 : 0,
        fill: "backwards"
      }
    );
  }
}

async function showQuestion() {
  reset();
  await nextTick();
  content.value?.scrollTo(0);
  question.value?.focus({ preventScroll: true });
}

/** The learner continues with the other exercises during the correction. */
function report() {
  const { id, variant } = exercise.value!;
  askReport(
    "The model compares the exercise with the sources. If it finds an error, it corrects the exercise. You can continue with the other exercises.",
    false
  ).onOk(async (text: string) => {
    try {
      await api("post", "/api/exercises/{exercise_id}/report", {
        path: { exercise_id: id },
        body: { variant, text }
      });
    } catch (reason) {
      notifyError(reason);
      return;
    }
    if (!data.value) return;
    data.value = {
      ...data.value,
      exercises: data.value.exercises.map(item =>
        item.id === id ? { ...item, correcting: true } : item
      )
    };
    void load();
    await slidePage(1, () => {
      session.value = removeExercise(session.value!, id);
      return showQuestion();
    });
  });
}

watch(data, (value, old) => {
  if (!value) {
    session.value = undefined;
    return;
  }
  const ready = old?.exercises.filter(
    ({ id, correcting }) =>
      correcting &&
      !value.exercises.some(item => item.id === id && item.correcting)
  );
  if (!session.value || !ready?.length) return;
  const corrected = new Set<number>();
  for (const { id, variant } of ready) {
    const item = value.exercises.find(item => item.id === id);
    if (!item) continue;
    if (item.correction_error) {
      notifyError(
        new ApiError(
          `The model did not correct the exercise. ${item.correction_error}`
        )
      );
    } else if (item.variant === variant) {
      Notify.create(
        "The model found no error, so the exercise did not change. If you are sure, report the error again with more details."
      );
    } else {
      corrected.add(id);
      Notify.create("The corrected exercise is ready.");
    }
  }
  // The results stay until the learner starts again.
  if (exercise.value || !session.value.exercises.length) {
    session.value = addExercises(
      session.value,
      value.exercises.map(item => ({
        ...item,
        passed: item.passed && !corrected.has(item.id)
      }))
    );
  }
});

const nextLabel = computed(() => {
  const left = session.value!.queue.length;
  return left === 1 && isPassed(result.value!.score)
    ? "Show the results"
    : left === 1
      ? "Try again"
      : "Next exercise";
});

function record() {
  if (result.value) {
    session.value = recordScore(session.value!, result.value.score);
  }
}

async function next(event: Event) {
  // The second click of a double click on "Check the answer" must not hide the feedback.
  if ((event as MouseEvent).detail > 1 || busy.value) return;
  const { queue, scores } = recordScore(session.value!, result.value!.score);
  let variant: Exercise | undefined;
  if (queue[0] && scores[queue[0].id]) {
    busy.value = true;
    try {
      variant = await loadVariant(queue[0].id);
    } catch (reason) {
      notifyError(reason);
      return;
    } finally {
      busy.value = false;
    }
  }
  await slidePage(1, () => {
    if (!result.value) return undefined;
    record();
    if (variant) session.value = updateExercise(session.value!, variant);
    return showQuestion();
  });
}

const isUnchecked = () => !!exercise.value && isStarted.value && !result.value;

/** The answer to the open dialog. A second navigation waits for the same answer. */
let leaving: Promise<boolean> | undefined;

/**
 * Is false if the learner wants to stay with an answer that is not checked. A check that
 * runs continues without the page.
 */
const canLeave = () =>
  busy.value ||
  !isUnchecked() ||
  (leaving ??= new Promise<boolean>(resolve => {
    $q.dialog({
      title: "Leave this answer?",
      message:
        "The app did not check this answer. It is lost if you leave. Your checked answers are saved.",
      ok: { label: "Leave", color: "primary" },
      cancel: {
        label: "Stay",
        outline: true,
        color: "primary",
        // The dialog calls onDismiss only after its animation.
        onClickCapture: () => resolve(false)
      }
    })
      .onOk(() => resolve(true))
      .onDismiss(() => resolve(false));
  }).finally(() => (leaving = undefined)));

async function finish() {
  if (!(await canLeave())) return;
  await slidePage(1, async () => {
    record();
    reset();
    session.value = { ...session.value!, queue: [] };
    await nextTick();
    content.value?.scrollTo(0);
  });
}

onBeforeRouteLeave(canLeave);
// The browser history can come back to this page after the learner stays.
onBeforeRouteUpdate((to, from) => to.path === from.path || canLeave());

const warnBeforeUnload = (event: BeforeUnloadEvent) => {
  if (isUnchecked()) event.preventDefault();
};
onMounted(() => window.addEventListener("beforeunload", warnBeforeUnload));
onBeforeUnmount(() => {
  closed = true;
  window.removeEventListener("beforeunload", warnBeforeUnload);
});
</script>

<style scoped lang="scss">
.content {
  max-width: 760px;
  margin: 0 auto;
  padding-right: 16px;
  padding-left: 16px;
}

.question {
  font-size: 1.25rem;
  font-weight: 600;
  line-height: 1.4;

  @media (min-width: $breakpoint-md-min) {
    font-size: 1.4375rem;
  }

  :deep(pre) {
    font-size: 0.9375rem;
    font-weight: 400;
  }
}

/* On a low screen, the footer comes after the answer and scrolls with it. The negative
   margin removes the space that Quasar reserves for a fixed footer. */
.page-content:has(.q-footer) {
  --height: calc(100dvh - var(--header-height));
  height: var(--height);
  margin-bottom: calc(var(--content-height) - var(--height));

  .q-footer {
    position: relative;
  }
}
</style>
