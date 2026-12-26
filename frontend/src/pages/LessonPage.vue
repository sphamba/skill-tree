<template>
  <q-page :style="theme" :style-fn="pageStyle">
    <app-header
      :title="concept?.title ?? 'Lesson'"
      :icon="concept"
      :subtitle="themeTitle"
      :back="treeLink"
      back-label="Back to the skill tree"
    >
      <q-btn
        v-if="shown"
        flat
        :round="!$q.screen.gt.sm"
        :disable="busy || lesson!.state === 'writing'"
        :icon="symRoundedEditNote"
        :label="$q.screen.gt.sm ? 'Rewrite lesson' : undefined"
        aria-label="Rewrite lesson"
        @click="rewrite"
      />
    </app-header>

    <div
      ref="content"
      class="lesson-content relative-position"
      @scrollend="saveScroll"
    >
      <load-state :ready="!!data" :error @retry="load">
        <div v-if="!lesson || !concept" class="q-pa-xl text-center">
          <h2 class="text-h5 q-mb-md">
            This subject does not have this concept
          </h2>
          <q-btn
            outline
            :icon="symRoundedAccountTree"
            label="Skill tree"
            :to="{ name: 'tree', params: { subjectId } }"
          />
        </div>

        <div
          v-else-if="!lesson.pages.length"
          class="empty column items-center gap-lg q-pa-lg text-center"
        >
          <missing-concepts
            v-if="missing.length"
            :subject-id
            :concepts="missing"
          />
          <div v-if="lesson.state === 'writing'" role="status">
            <q-spinner size="40px" class="q-mb-md" />
            <h2 class="text-h5 q-mb-md">The model writes this lesson</h2>
            <p>
              This can take a few minutes. You can leave this page. The work
              continues.
            </p>
          </div>
          <div v-else>
            <h2 class="text-h5 q-mb-md">This concept has no lesson yet</h2>
            <p
              v-if="lesson.error"
              role="alert"
              class="text-negative lines break-word"
            >
              <q-icon :name="symRoundedWarning" size="sm" /> {{ lesson.error }}
            </p>
            <p v-if="!concept.from_sources">{{ NO_SOURCE }}</p>
            <q-btn
              color="primary"
              :loading="busy"
              :icon="symRoundedEditNote"
              :label="lesson.error ? 'Try again' : 'Write the lesson'"
              @click="write('')"
            />
          </div>
        </div>

        <div v-else-if="!shown" class="q-pa-xl text-center">
          <h2 class="text-h5 q-mb-md">This lesson has no page {{ page }}</h2>
          <q-btn
            color="primary"
            label="Go to the first page"
            :to="pageLink(1)"
            replace
          />
        </div>

        <div v-else class="lesson">
          <figure class="row flex-center">
            <lesson-illustration
              :key="shown.id"
              :illustration="shown.illustration"
              class="illustration"
            />
          </figure>
          <article
            ref="text"
            tabindex="-1"
            :aria-label="`Page ${page} of ${lesson.pages.length}`"
            class="column no-wrap gap-md"
          >
            <div
              v-if="lesson.state === 'writing'"
              role="status"
              class="note row no-wrap items-center"
            >
              <q-spinner size="24px" class="q-mr-md" style="flex: none" />
              {{
                lesson.correcting
                  ? "The model examines your report. You can read this lesson until the correction is ready."
                  : "The model writes new content. You can read this lesson until it is ready."
              }}
            </div>
            <div v-else-if="lesson.error" role="alert" class="note">
              <p class="text-negative lines break-word">
                <q-icon :name="symRoundedWarning" size="sm" />
                The new content is not complete. {{ lesson.error }}
              </p>
              <q-btn
                outline
                :loading="busy"
                label="Try again"
                @click="write('')"
              />
            </div>
            <div
              v-else-if="lesson.new_information"
              class="note row items-center justify-between gap-md"
            >
              <span>
                <q-icon :name="symRoundedInfo" size="sm" />
                New information about this concept is available
              </span>
              <div class="row no-wrap gap-md">
                <q-btn
                  outline
                  :disable="busy"
                  label="Rewrite lesson"
                  @click="rewrite"
                />
                <q-btn flat :disable="busy" label="Hide" @click="hideNote" />
              </div>
            </div>
            <missing-concepts
              v-if="missing.length && page === 1"
              :subject-id
              :concepts="missing"
            />
            <markdown-text
              :text="shown.text"
              class="text"
              @concept="openConcept"
            />
            <q-expansion-item
              v-if="shown.references.length"
              :key="shown.id"
              label="References"
              header-class="text-subtitle1 q-px-sm"
            >
              <reference-list :references="shown.references" />
            </q-expansion-item>
            <p v-if="!concept.from_sources" class="text-body2 text-secondary">
              <q-icon :name="STATUS.outside.icon" size="xs" />
              {{ NO_SOURCE }}
            </p>
            <q-btn
              flat
              color="secondary"
              class="self-start"
              :icon="symRoundedFlag"
              label="Report an error"
              :disable="busy || lesson.state === 'writing'"
              @click="report(shown.id)"
            />
          </article>
        </div>
      </load-state>
    </div>

    <q-footer v-if="shown">
      <div class="footer row items-center justify-center q-pa-sm">
        <q-btn
          flat
          round
          :disable="page === 1"
          :icon="symRoundedArrowBackIosNew"
          aria-label="Previous page"
          @click="turn(-1)"
        />
        <lesson-dots :pages="lesson!.pages.length" :present="page" />
        <q-btn
          v-if="page < lesson!.pages.length"
          round
          unelevated
          class="next"
          :icon="symRoundedArrowForwardIos"
          aria-label="Next page"
          @click="turn(1)"
        />
        <q-btn
          v-else-if="concept!.exercises"
          color="primary"
          class="exercises"
          :icon="symRoundedEditNote"
          label="Do the exercises"
          :to="{ name: 'exercises', params: { subjectId, conceptId } }"
        />
      </div>
    </q-footer>

    <q-dialog
      v-model="cardOpen"
      :position="$q.screen.gt.sm ? 'standard' : 'bottom'"
      :aria-label="linked?.concept.title"
    >
      <q-card v-if="linked" class="card" :style="linked.color">
        <concept-summary
          class="q-pb-md"
          :concept="linked.concept"
          :status="linked.status"
          @close="cardOpen = false"
        >
          <q-btn
            outline
            class="self-start"
            :icon="symRoundedAccountTree"
            label="Open in the skill tree"
            @click="leaveFor(linked.concept.id)"
          />
        </concept-summary>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup lang="ts">
import {
  symRoundedAccountTree,
  symRoundedArrowBackIosNew,
  symRoundedArrowForwardIos,
  symRoundedEditNote,
  symRoundedFlag,
  symRoundedInfo,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";
import { Notify, useQuasar } from "quasar";
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  useTemplateRef,
  watch
} from "vue";
import { useRouter } from "vue-router";

import { api, ApiError, notifyError, type Schemas } from "@/api/client";
import { themeColor, type ThemeColor } from "@/colors";
import AppHeader from "@/components/AppHeader.vue";
import ConceptSummary from "@/components/ConceptSummary.vue";
import LessonDots from "@/components/LessonDots.vue";
import LessonIllustration from "@/components/LessonIllustration.vue";
import LoadState from "@/components/LoadState.vue";
import MarkdownText from "@/components/MarkdownText.vue";
import MissingConcepts from "@/components/MissingConcepts.vue";
import ReferenceList from "@/components/ReferenceList.vue";
import { useLoad } from "@/composables/load";
import { usePolling } from "@/composables/polling";
import { conceptStatuses, missingConcepts } from "@/learning";
import { askReport } from "@/report";
import { useLibraryStore } from "@/stores/library";
import { STATUS } from "@/tree";

const NO_SOURCE =
  "Your documents do not explain this concept. The model uses its general knowledge, and can make errors.";

const {
  subjectId,
  conceptId,
  page = 1
} = defineProps<{
  subjectId: number;
  conceptId: number;
  page?: number | undefined;
}>();

const $q = useQuasar();
const router = useRouter();

const { data, error, load, refresh } = useLoad(async () => {
  const [tree, lesson] = await Promise.all([
    api("get", "/api/subjects/{subject_id}/tree", {
      path: { subject_id: subjectId }
    }),
    api("get", "/api/concepts/{concept_id}/lesson", {
      path: { concept_id: conceptId }
    }).catch(reason => {
      if (reason instanceof ApiError && reason.status === 404) return undefined;
      throw reason;
    })
  ]);
  return { tree, lesson };
});
void load();

const lesson = computed(() => data.value?.lesson);
usePolling(refresh, () => lesson.value?.state === "writing");

const library = useLibraryStore();
const tree = computed(() => data.value?.tree ?? library.trees.get(subjectId));
const themeOf = ({ theme_id }: Schemas["ConceptNode"]) =>
  tree.value!.themes.findIndex(({ id }) => id === theme_id);
const concept = computed(() =>
  tree.value?.concepts.find(({ id }) => id === conceptId)
);
const theme = computed(() =>
  themeColor(concept.value ? themeOf(concept.value) : 0)
);
const themeTitle = computed(
  () => concept.value && tree.value?.themes[themeOf(concept.value)]?.title
);
const missing = computed(() =>
  concept.value && !concept.value.completed
    ? missingConcepts(tree.value!, concept.value)
    : []
);

const shown = computed(() =>
  concept.value ? lesson.value?.pages[page - 1] : undefined
);

const treeLink = computed(() => ({
  name: "tree",
  params: { subjectId, conceptId }
}));
const pageLink = (number: number) => ({
  name: "lesson",
  params: { subjectId, conceptId, page: number }
});

function turn(step: number) {
  const target = page + step;
  if (shown.value && lesson.value?.pages[target - 1]) {
    void router.push(pageLink(target));
  }
}

/** The space between the header and the footer. Only the content in it scrolls. */
const pageStyle = (offset: number) => ({
  "--content-height": `calc(100dvh - ${offset}px)`
});

const content = useTemplateRef("content");
const text = useTemplateRef("text");
/** The browser history keeps the scroll position of the window only. */
function saveScroll() {
  const lessonScroll = content.value?.scrollTop;
  window.history.replaceState({ ...window.history.state, lessonScroll }, "");
}
watch(
  [text, () => page],
  () => {
    const { lessonScroll = 0 } = window.history.state;
    content.value?.scrollTo({ top: lessonScroll });
    text.value?.focus({ preventScroll: true });
  },
  { flush: "post" }
);

/** Dialogs, menus, text fields and wide equations use the arrow keys themselves. */
function turnWithKey(event: KeyboardEvent) {
  const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
  const target = event.target as HTMLElement;
  if (
    !step ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    document.querySelector(".q-dialog, .q-menu") ||
    (target.closest(".markdown") && target.scrollWidth > target.clientWidth)
  ) {
    return;
  }
  turn(step);
}
onMounted(() => window.addEventListener("keydown", turnWithKey));
onBeforeUnmount(() => window.removeEventListener("keydown", turnWithKey));

const busy = ref(false);
async function send(request: Promise<unknown>) {
  busy.value = true;
  try {
    await request;
  } catch (reason) {
    notifyError(reason);
  }
  await load();
  busy.value = false;
}

const write = (instruction: string) =>
  send(
    api("post", "/api/concepts/{concept_id}/lesson", {
      path: { concept_id: conceptId },
      body: { instruction }
    })
  );

async function hideNote() {
  await send(
    api("delete", "/api/concepts/{concept_id}/new-information", {
      path: { concept_id: conceptId }
    })
  );
  if (!lesson.value?.new_information) {
    text.value?.focus({ preventScroll: true });
  }
}

const report = (page_id: number) =>
  askReport(
    "The model compares your report with the sources, and corrects only the pages with the error.",
    true
  ).onOk((text: string) =>
    send(
      api("post", "/api/concepts/{concept_id}/lesson/report", {
        path: { concept_id: conceptId },
        body: { page_id, text }
      })
    )
  );

const rewrite = () =>
  $q
    .dialog({
      title: "Rewrite this lesson?",
      message:
        "The new lesson replaces this one. You can read this lesson until the new one is ready.",
      prompt: {
        model: "",
        type: "textarea",
        label: "What do you want to change? (optional)",
        outlined: true,
        maxlength: 500,
        counter: true
      },
      ok: { label: "Rewrite lesson", color: "primary" },
      cancel: { label: "Cancel", outline: true, color: "primary" }
    })
    .onOk(write);

watch(lesson, (value, old) => {
  if (!value || value.state === "writing" || old?.state !== "writing") return;
  const isSame = value.pages.every(({ id }, i) => id === old.pages[i]?.id);
  if (!isSame && !old.correcting) void router.replace(pageLink(1));
  if (value.state !== "ready") return;
  Notify.create(
    !old.correcting
      ? "The new content is ready."
      : isSame
        ? "The model found no error, so the lesson did not change. If you are sure, report the error again with more details."
        : "The lesson is corrected."
  );
});

const cardOpen = ref(false);
/** The concept of the card. It stays while the card closes. */
const linked = shallowRef<{
  concept: Schemas["ConceptNode"];
  status: keyof typeof STATUS;
  color: ThemeColor;
}>();

function openConcept(id: number) {
  const { tree } = data.value!;
  const target = tree.concepts.find(item => item.id === id);
  if (!target) return;
  linked.value = {
    concept: target,
    status: conceptStatuses(tree).get(id)!,
    color: themeColor(themeOf(target))
  };
  cardOpen.value = true;
}

const leaveFor = (id: number) =>
  $q
    .dialog({
      title: "Leave this lesson?",
      message:
        "The skill tree opens at the other concept, and this lesson closes.",
      ok: { label: "Leave", color: "primary" },
      cancel: { label: "Stay", outline: true, color: "primary" }
    })
    .onOk(() =>
      router.push({ name: "tree", params: { subjectId, conceptId: id } })
    );
</script>

<style scoped lang="scss">
.lesson-content {
  height: var(--content-height);
  overflow: hidden auto;
  overscroll-behavior: contain;
}

.empty {
  max-width: 640px;
  margin: 0 auto;
}

figure {
  margin: 0;
  padding: 16px;
  background: var(--surface);
}

.illustration {
  width: 100%;
  max-height: 44svh;
}

article {
  padding: 20px 16px 28px;
}

.text {
  font-size: 1.125rem;
  line-height: 1.55;

  :deep(h2) {
    font-family: var(--display-font);
    font-size: 1.375rem;
  }
}

.footer {
  gap: 6px;
}

.next {
  color: var(--on-theme);
  background: var(--theme);
}

.exercises {
  flex: 1 0 100%;
}

.card {
  width: 480px;
}

@media (min-width: $breakpoint-md-min) {
  .lesson {
    display: grid;
    grid-template-columns: minmax(0, 11fr) minmax(0, 9fr);
    min-height: 100%;
  }

  figure {
    position: sticky;
    top: 0;
    height: var(--content-height);
    padding: 32px;
  }

  .illustration {
    max-width: 760px;
    max-height: calc(var(--content-height) - 64px);
  }

  article {
    align-self: center;
    max-width: 680px;
    padding: 32px;
  }

  .text {
    font-size: 1.25rem;

    :deep(h2) {
      font-size: 1.625rem;
    }
  }

  .footer {
    gap: 16px;
  }

  .exercises {
    flex: none;
  }
}
</style>
