<template>
  <q-page
    :style-fn="pageStyle"
    tabindex="-1"
    @keydown.esc="shownConcept && wide && close()"
  >
    <app-header
      :title="subject ? `Ingestion for ${subject.title}` : 'Ingestion'"
      :subtitle="source?.title"
      :back="{ name: 'references', params: { subjectId } }"
      back-label="Back to the references"
    >
      <template v-if="wide">
        <q-btn
          v-for="{ label, icon, primary, run } in actions"
          :key="label"
          class="q-mr-sm"
          color="primary"
          :outline="!primary"
          :icon
          :label
          :disable="busy"
          @click="run"
        />
      </template>
    </app-header>

    <page-content>
      <div class="row no-wrap">
        <div v-if="!state" class="col">
          <load-state :ready="data === null" :error @retry="load">
            <div class="q-pa-xl text-center">
              <h2 class="text-h5 q-pb-md">This ingestion does not exist</h2>
              <q-btn
                color="primary"
                :icon="symRoundedDescription"
                label="Open the references"
                :to="{ name: 'references', params: { subjectId } }"
              />
            </div>
          </load-state>
        </div>

        <template v-else-if="state.draft">
          <div class="col" style="min-width: 0">
            <template v-if="!wide">
              <div class="q-pa-md">
                <load-state ready :error @retry="load" />
                <ingestion-progress v-bind="progress" @resume="resume" />
              </div>
              <q-tabs v-model="tab" no-caps aria-label="Views of the draft">
                <q-tab name="tree" label="Tree" />
                <q-tab name="summary" label="Summary">
                  <q-badge
                    v-if="failedPages"
                    color="negative"
                    class="q-mt-xs badge"
                    :label="`${plural(failedPages, 'page')} failed`"
                  />
                </q-tab>
              </q-tabs>
              <draft-summary
                v-if="tab === 'summary'"
                v-bind="state.draft"
                :busy
                class="q-pa-md"
                @select="open"
                @resume="resume"
              />
            </template>
            <template v-if="wide || tab === 'tree'">
              <p
                v-if="!state.draft.view.concepts.length"
                class="q-pa-xl text-center text-secondary"
              >
                The tree has no concepts yet.
                {{
                  isWorking(state.ingestion) ? "New concepts appear here." : ""
                }}
              </p>
              <skill-tree
                v-else
                v-model:theme="theme"
                v-bind="state.draft.view"
                :selected="shownConcept?.concept.id"
                @select="open"
              />
            </template>
          </div>

          <template v-if="wide">
            <aside v-show="!shownConcept" class="side-panel panel q-pa-md">
              <load-state ready :error @retry="load" />
              <ingestion-progress
                v-bind="progress"
                class="q-mb-lg"
                @resume="resume"
              />
              <draft-summary
                v-bind="state.draft"
                :busy
                @select="open"
                @resume="resume"
              />
            </aside>
            <transition name="rise">
              <aside
                v-if="shownConcept"
                ref="aside"
                class="side-panel panel"
                tabindex="-1"
              >
                <draft-concept
                  v-bind="shownConcept"
                  :key="shownConcept.concept.id"
                  :source="sourceOrId"
                  @close="close"
                  @select="open"
                />
              </aside>
            </transition>
          </template>
          <q-dialog
            v-else
            :model-value="!!shownConcept"
            position="bottom"
            no-route-dismiss
            :aria-label="panel?.concept.title"
            @update:model-value="close"
          >
            <q-card v-if="panel" class="full-width">
              <draft-concept
                v-bind="panel"
                :key="panel.concept.id"
                :source="sourceOrId"
                @close="close"
                @select="open"
              />
            </q-card>
          </q-dialog>

          <condense-dialog
            v-model="condensing"
            :count="draftSize"
            @condense="condense"
          />
        </template>

        <div v-else class="col q-pa-md">
          <div class="q-mx-auto q-mt-lg" style="max-width: 560px">
            <load-state ready :error @retry="load" />
            <ingestion-progress v-bind="progress" @resume="resume" />
            <section v-if="state.failedConcepts.length" class="q-mt-lg">
              <h3 class="text-subtitle1 text-negative">
                <q-icon :name="symRoundedWarning" size="sm" />
                {{ plural(state.failedConcepts.length, "concept") }} without a
                complete lesson and exercises
              </h3>
              <p class="text-body2 text-secondary">
                Open a concept to try again.
              </p>
              <q-list role="none" separator>
                <q-item
                  v-for="{ id, title } in state.failedConcepts"
                  :key="id"
                  class="q-px-sm"
                  :to="{ name: 'tree', params: { subjectId, conceptId: id } }"
                >
                  <q-item-section class="break-word">{{
                    title
                  }}</q-item-section>
                  <q-item-section side>
                    <q-icon :name="symRoundedChevronRight" size="sm" />
                  </q-item-section>
                </q-item>
              </q-list>
            </section>
            <div class="row gap-md q-mt-lg">
              <q-btn
                v-if="state.ingestion.step === 'rejected'"
                color="primary"
                :icon="symRoundedDescription"
                label="Open the references"
                :to="{ name: 'references', params: { subjectId } }"
              />
              <q-btn
                v-else
                color="primary"
                :outline="isPaused(state.ingestion)"
                :icon="symRoundedAccountTree"
                label="Open the skill tree"
                :to="{ name: 'tree', params: { subjectId } }"
              />
            </div>
          </div>
        </div>
      </div>
    </page-content>

    <q-footer v-if="!wide && actions.length" class="q-pa-sm">
      <div class="row no-wrap" style="gap: 8px">
        <q-btn
          v-for="{ label, primary, run } in actions"
          :key="label"
          class="col q-px-xs"
          color="primary"
          :outline="!primary"
          :label
          :disable="busy"
          @click="run"
        />
      </div>
    </q-footer>
  </q-page>
</template>

<script setup lang="ts">
import {
  symRoundedAccountTree,
  symRoundedCheck,
  symRoundedChevronRight,
  symRoundedClose,
  symRoundedCloseFullscreen,
  symRoundedDescription,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";
import { useQuasar } from "quasar";
import {
  computed,
  nextTick,
  ref,
  shallowRef,
  useTemplateRef,
  watch
} from "vue";
import { useRoute, useRouter } from "vue-router";

import { api, notifyError, type Schemas } from "@/api/client";
import AppHeader from "@/components/AppHeader.vue";
import CondenseDialog from "@/components/CondenseDialog.vue";
import DraftConcept from "@/components/DraftConcept.vue";
import DraftSummary from "@/components/DraftSummary.vue";
import IngestionProgress from "@/components/IngestionProgress.vue";
import LoadState from "@/components/LoadState.vue";
import PageContent, { pageStyle } from "@/components/PageContent.vue";
import SkillTree from "@/components/SkillTree.vue";
import { useLoad } from "@/composables/load";
import { usePolling } from "@/composables/polling";
import {
  draftConcept,
  draftTree,
  type DraftConceptDetails,
  type DraftView
} from "@/draft";
import { isOpen, isPaused, isWorking } from "@/ingestion";
import { useLibraryStore } from "@/stores/library";
import { plural } from "@/text";
import type { Key } from "@/tree";

const { subjectId, ingestionId } = defineProps<{
  subjectId: number;
  ingestionId: number;
}>();

interface State {
  ingestion: Schemas["IngestionSummary"];
  /** Only before the approval. */
  draft?: {
    tree: Schemas["SubjectTree"];
    details: Schemas["IngestionDetails"];
    view: DraftView;
  };
  failedConcepts: Schemas["ConceptNode"][];
}

const $q = useQuasar();
const wide = computed(() => $q.screen.gt.sm);
const route = useRoute();
const router = useRouter();

const library = useLibraryStore();
void library.load();
const subject = computed(() =>
  library.subjects.find(({ id }) => id === subjectId)
);

const loadTree = () =>
  api("get", "/api/subjects/{subject_id}/tree", {
    path: { subject_id: subjectId }
  });
const path = { ingestion_id: ingestionId };

/** The draft is large, so it loads only if the short data changed. Null: not found. */
const { data, error, load, refresh } = useLoad(
  async (): Promise<State | null> => {
    const ingestion = (await api("get", "/api/ingestions")).find(
      ({ id, subject_id }) => id === ingestionId && subject_id === subjectId
    );
    if (!ingestion) return null;
    const old: State | null | undefined = data.value;
    if (
      old &&
      (Object.keys(ingestion) as (keyof typeof ingestion)[]).every(
        name => ingestion[name] === old.ingestion[name]
      )
    ) {
      return old;
    }
    if (isOpen(ingestion)) {
      const [details, tree] = await Promise.all([
        api("get", "/api/ingestions/{ingestion_id}", { path }),
        old?.draft?.tree ?? loadTree()
      ]);
      return {
        ingestion: details,
        draft: { tree, details, view: draftTree(tree, details) },
        failedConcepts: []
      };
    }
    const failedConcepts =
      ingestion.step !== "rejected" && ingestion.concepts_failed
        ? (await loadTree()).concepts.filter(
            ({ content_state, from_sources }) =>
              content_state === "failed" && from_sources
          )
        : [];
    return { ingestion, failedConcepts };
  }
);
const state = computed(() => data.value ?? undefined);
usePolling(
  refresh,
  () =>
    data.value === undefined ||
    (!!state.value && isWorking(state.value.ingestion))
);

const source = computed(() =>
  library.sources.find(({ id }) => id === state.value?.ingestion.source_id)
);
const sourceOrId = computed(() => ({
  id: state.value!.ingestion.source_id,
  title: source.value?.title ?? "Document"
}));
const failedPages = computed(() => state.value?.ingestion.pages_failed ?? 0);
const draftSize = computed(
  () => Object.keys(state.value?.draft?.details.draft.concepts ?? {}).length
);

const busy = ref(false);
const progress = computed(() => ({
  ingestion: state.value!.ingestion,
  busy: busy.value
}));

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

const resume = () =>
  send(api("post", "/api/ingestions/{ingestion_id}/resume", { path }));
const condensing = ref(false);
const condense = (max_concepts: number) =>
  send(
    api("post", "/api/ingestions/{ingestion_id}/condense", {
      path,
      body: { max_concepts }
    })
  );

function confirm(title: string, message: string, label: string) {
  return $q.dialog({
    title,
    message,
    ok: { label, color: "primary" },
    cancel: { label: "Cancel", outline: true, color: "primary" }
  });
}

function confirmReject() {
  const review = state.value?.ingestion.step === "review";
  confirm(
    review ? "Reject the draft?" : "Stop and reject the draft?",
    "The draft is lost, and you cannot get it back. The subject does not change. The document stays in your library.",
    review ? "Reject the draft" : "Stop and reject"
  ).onOk(() =>
    send(api("post", "/api/ingestions/{ingestion_id}/reject", { path }))
  );
}

function confirmApprove() {
  confirm(
    "Approve the draft?",
    [
      "The app adds the full draft to the subject, and you cannot undo it. Then it writes the lessons and exercises.",
      failedPages.value &&
        `The draft contains nothing from the ${plural(failedPages.value, "page")} that failed.`
    ]
      .filter(Boolean)
      .join(" "),
    "Approve the draft"
  ).onOk(() =>
    send(api("post", "/api/ingestions/{ingestion_id}/approve", { path }))
  );
}

const actions = computed(() => {
  if (!state.value || !isOpen(state.value.ingestion)) return [];
  const review = state.value.ingestion.step === "review";
  const reject = {
    label: review ? "Reject" : "Stop",
    icon: symRoundedClose,
    primary: false,
    run: confirmReject
  };
  if (!review) return [reject];
  return [
    ...(draftSize.value > 1
      ? [
          {
            label: "Condense",
            icon: symRoundedCloseFullscreen,
            primary: false,
            run: () => {
              condensing.value = true;
            }
          }
        ]
      : []),
    reject,
    {
      label: "Approve",
      icon: symRoundedCheck,
      primary: true,
      run: confirmApprove
    }
  ];
});

const tab = ref("tree");

const shownConcept = computed(() => {
  const draft = state.value?.draft;
  return (
    draft &&
    draftConcept(
      draft.view,
      draft.tree,
      draft.details,
      route.query.concept?.toString()
    )
  );
});
/** The content of the drawer. It stays while the drawer closes. */
const panel = shallowRef<DraftConceptDetails>();
watch(
  shownConcept,
  value => {
    if (value) panel.value = value;
  },
  { immediate: true }
);

const theme = computed<Key | undefined>({
  get: () => route.query.theme?.toString(),
  set: id => {
    if (id !== theme.value) void router.push({ query: { theme: id } });
  }
});

let opener: Element | null = null;
function open(id: Key) {
  // A list item of Quasar gives the focus to an element in it.
  if (!shownConcept.value) {
    opener = document.activeElement?.closest('[tabindex="0"]') ?? null;
  }
  void router.push({
    query: { ...(theme.value && { theme: theme.value }), concept: id }
  });
}

/** Goes back if the page before this one is the same page without the panel. */
function close() {
  if (!shownConcept.value) return;
  const back = router.options.history.state.back?.toString();
  if (back?.split("?")[0] === route.path && !back.includes("concept=")) {
    router.back();
  } else {
    void router.push({
      query: wide.value ? {} : { theme: shownConcept.value.concept.theme }
    });
  }
}

const aside = useTemplateRef("aside");
watch(
  () => shownConcept.value?.concept.id,
  async (id, old) => {
    if (!wide.value) return;
    await nextTick();
    if (id !== undefined) aside.value?.focus({ preventScroll: true });
    else if (old !== undefined) {
      const target = opener?.isConnected
        ? opener
        : document.querySelector(`[data-concept="${CSS.escape(`${old}`)}"]`);
      (target as HTMLElement | null)?.focus({ preventScroll: true });
    }
  }
);
</script>

<style scoped lang="scss">
.panel {
  flex: none;
  border-right: 0;
  border-left: 1px solid var(--line);
}

.badge {
  color: var(--page);
}
</style>
