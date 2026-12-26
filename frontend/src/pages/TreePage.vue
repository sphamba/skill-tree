<template>
  <q-page
    :style-fn="pageStyle"
    tabindex="-1"
    @keydown.esc="concept && wide && close()"
  >
    <app-header
      :title="subject?.title ?? 'Skill tree'"
      :icon="subject"
      :style="subject && subjectColor(subject)"
      :subtitle="
        progress.concepts
          ? `${progress.completed} of ${progress.concepts} concepts completed`
          : ''
      "
      :back="{ name: 'study', params: { subjectId } }"
      back-label="Back to the subjects"
    >
      <template v-if="wide" #default>
        <q-btn
          v-if="next"
          color="primary"
          no-wrap
          class="q-mr-sm"
          style="max-width: 360px"
          :icon="symRoundedMyLocation"
          @click="skillTree?.goTo(next.id)"
        >
          <span class="ellipsis q-ml-sm">Next: {{ next.title }}</span>
        </q-btn>
      </template>
      <template v-if="subject" #menu>
        <q-item clickable role="menuitem" @click="edit(subject)">
          <q-item-section avatar>
            <q-icon :name="symRoundedEdit" />
          </q-item-section>
          <q-item-section>Edit the subject</q-item-section>
        </q-item>
        <q-item clickable role="menuitem" @click="remove(subject)">
          <q-item-section avatar>
            <q-icon :name="symRoundedDelete" />
          </q-item-section>
          <q-item-section>Delete the subject</q-item-section>
        </q-item>
      </template>
    </app-header>

    <page-content>
      <div class="row no-wrap">
        <div class="col" style="min-width: 0">
          <load-state :ready="!!data" :error @retry="load">
            <div v-if="!data?.tree.concepts.length" class="q-pa-xl text-center">
              <h2 class="text-h5 q-mb-md">This subject has no concepts yet</h2>
              <p>
                Select a document. The app reads it and proposes the themes and
                concepts of the subject.
              </p>
              <q-btn
                color="primary"
                :icon="symRoundedDescription"
                label="Open the references"
                :to="{ name: 'references', params: { subjectId } }"
              />
            </div>
            <skill-tree
              v-else
              ref="skillTree"
              v-model:theme="theme"
              v-bind="data.view"
              :selected="concept?.id"
              :next="next?.id"
              :change
              @select="open"
            />
          </load-state>
        </div>

        <transition name="panel">
          <aside
            v-if="wide && panel && concept"
            ref="aside"
            class="side-panel concept-panel"
            tabindex="-1"
          >
            <concept-panel
              v-bind="panel"
              :key="panel.concept.id"
              @close="close"
              @requested="load"
            />
          </aside>
        </transition>
      </div>
    </page-content>

    <template v-if="!wide">
      <q-footer v-if="next" class="q-pa-sm">
        <q-btn
          color="primary"
          no-wrap
          class="full-width"
          :icon="symRoundedMyLocation"
          @click="skillTree?.goTo(next.id)"
        >
          <span class="ellipsis q-ml-sm">Next: {{ next.title }}</span>
        </q-btn>
      </q-footer>
      <q-dialog
        :model-value="!!concept"
        position="bottom"
        no-route-dismiss
        :aria-label="panel?.concept.title"
        @update:model-value="close"
      >
        <q-card v-if="panel" class="full-width">
          <concept-panel
            v-bind="panel"
            :key="panel.concept.id"
            @close="close"
            @requested="load"
          />
        </q-card>
      </q-dialog>
    </template>
  </q-page>
</template>

<script setup lang="ts">
import {
  symRoundedDelete,
  symRoundedDescription,
  symRoundedEdit,
  symRoundedMyLocation
} from "@quasar/extras/material-symbols-rounded";
import { Notify, useQuasar } from "quasar";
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
import { useRoute, useRouter } from "vue-router";

import { api, type Schemas } from "@/api/client";
import { subjectColor, themeColor } from "@/colors";
import AppHeader from "@/components/AppHeader.vue";
import ConceptPanel from "@/components/ConceptPanel.vue";
import LoadState from "@/components/LoadState.vue";
import PageContent, { pageStyle } from "@/components/PageContent.vue";
import SkillTree from "@/components/SkillTree.vue";
import { useLoad } from "@/composables/load";
import { usePolling } from "@/composables/polling";
import { useSubjectActions } from "@/composables/subject";
import {
  conceptStatuses,
  isCounted,
  missingConcepts,
  nextConcept
} from "@/learning";
import { isReduced, pageArrival, time } from "@/motion";
import { correctionResults } from "@/report";
import { useLibraryStore } from "@/stores/library";
import { progressTree, treeChange, type Key, type TreeChange } from "@/tree";

const { subjectId, conceptId = undefined } = defineProps<{
  subjectId: number;
  conceptId?: number | undefined;
}>();

const $q = useQuasar();
const wide = computed(() => $q.screen.gt.sm);
const route = useRoute();
const router = useRouter();

const library = useLibraryStore();
void library.load();
const subject = computed(() =>
  library.subjects.find(({ id }) => id === subjectId)
);
const { edit, remove } = useSubjectActions();
const withStatuses = (tree: Schemas["SubjectTree"]) => ({
  tree,
  view: progressTree(tree),
  statuses: conceptStatuses(tree)
});
type TreeData = ReturnType<typeof withStatuses>;
const { data, error, load, refresh } = useLoad(async (): Promise<TreeData> => {
  const tree = await api("get", "/api/subjects/{subject_id}/tree", {
    path: { subject_id: subjectId }
  });
  const shown: TreeData | undefined = data.value;
  // The same object does not draw the tree again.
  return shown && JSON.stringify(shown.tree) === JSON.stringify(tree)
    ? shown
    : withStatuses(tree);
});
const seen = library.trees.get(subjectId);
if (seen) data.value = withStatuses(seen);
const practiced = library.practiced.get(subjectId) ?? [];
/** What became different since the learner saw the tree. */
const change = shallowRef<TreeChange>();
watch(data, (value, old) => {
  if (!value) return;
  library.trees.set(subjectId, value.tree);
  for (const message of correctionResults(old?.tree, value.tree)) {
    Notify.create(message);
  }
  const found = old && treeChange(old.tree, value.tree, practiced);
  if (!found) return;
  completed = found.completed;
  if (!isReduced()) change.value = found;
});
usePolling(refresh, () =>
  Boolean(
    data.value?.tree.concepts.some(
      ({ content_state, correcting }) =>
        correcting || content_state === "writing"
    )
  )
);

const progress = computed(() => {
  const counted = data.value?.tree.concepts.filter(isCounted) ?? [];
  return {
    concepts: counted.length,
    completed: counted.filter(({ completed }) => completed).length
  };
});
const next = computed(() => data.value && nextConcept(data.value.tree));
/** The learner possibly completed this concept. The new tree tells it. */
const practicedConcept = practiced
  .map(id => seen?.concepts.find(item => item.id === id))
  .findLast(item => item && !item.completed);
/** The page goes to the practiced concept, and the URL still has a different place. */
const isArriving = ref(!!practicedConcept);
const concept = computed(() =>
  isArriving.value
    ? undefined
    : data.value?.tree.concepts.find(({ id }) => id === conceptId)
);

/** The content of the panel. It stays while the drawer closes. */
const panel = shallowRef<InstanceType<typeof ConceptPanel>["$props"]>();
function showPanel(value: Schemas["ConceptNode"] | undefined) {
  if (!value || !data.value) return;
  const { tree, statuses } = data.value;
  panel.value = {
    subjectId,
    concept: value,
    status: statuses.get(value.id)!,
    strengthen: tree.to_strengthen.includes(value.id),
    color: themeColor(tree.themes.findIndex(({ id }) => id === value.theme_id)),
    missing: missingConcepts(tree, value)
  };
}
watch(concept, showPanel, { immediate: true });

const place = (id: number | undefined, themeId: Key | undefined) => ({
  name: "tree",
  params: { subjectId, conceptId: id ?? null },
  query: themeId === undefined ? {} : { theme: themeId }
});

const theme = computed<Key | undefined>({
  get: () =>
    isArriving.value
      ? practicedConcept!.theme_id
      : Number(route.query.theme) || undefined,
  set: id => {
    if (id !== theme.value) void router.push(place(undefined, id));
  }
});

const open = (id: Key) => router.push(place(Number(id), theme.value));

/** Goes back if the tree without the panel is the page before this one. */
function close() {
  if (!concept.value) return;
  const target = place(
    undefined,
    wide.value ? undefined : concept.value.theme_id
  );
  const [before] = String(router.options.history.state.back).split("?");
  if (before === router.resolve(target).path) router.back();
  else void router.push(target);
}

const skillTree = useTemplateRef("skillTree");
const aside = useTemplateRef("aside");

let completed: Key | undefined;
let isClosed = false;
/** The tree goes to the next concept only if the learner does nothing before. */
let canMove = !!practicedConcept;
const stay = () => (canMove = false);
const actions = ["pointerdown", "wheel", "keydown", "popstate"];
onMounted(() => {
  for (const name of actions) {
    window.addEventListener(name, stay, { capture: true, passive: true });
  }
});
let timer: ReturnType<typeof setTimeout> | undefined;
onBeforeUnmount(() => {
  isClosed = true;
  clearTimeout(timer);
  for (const name of actions) window.removeEventListener(name, stay, true);
});

/** Shows a concept without its panel. */
async function visit({ id, theme_id }: Schemas["ConceptNode"]) {
  await router.replace(place(undefined, wide.value ? undefined : theme_id));
  isArriving.value = false;
  await nextTick();
  skillTree.value?.show(id, { focus: true });
}

async function arrive() {
  const asked = route.fullPath;
  if (practicedConcept) await visit(practicedConcept);
  await load();
  if (isClosed) return;
  if (!error.value) library.practiced.delete(subjectId);
  if (!practicedConcept || !canMove) return;
  if (completed === undefined) {
    stay();
    void router.replace(asked);
  } else if (isReduced()) void goToNext();
  else if (completed !== practicedConcept.id) {
    void visit(data.value!.tree.concepts.find(({ id }) => id === completed)!);
  }
}
void arrive();

const wait = (name: string) =>
  new Promise(resolve => (timer = setTimeout(resolve, time(name))));

/** Shows the parts of the change one after the other, then goes to the next concept. */
async function play() {
  await pageArrival();
  if (isClosed) return;
  const show = async (part: number, name: string) => {
    change.value = { ...change.value!, part };
    await wait(name);
  };
  await show(1, "--grow-time");
  await show(2, "--wave-time");
  await show(3, "--celebrate-time");
  if (canMove && next.value) {
    if (!wide.value && next.value.theme_id !== theme.value) {
      // The other theme shows its lines and concepts when it arrives.
      change.value = { ...change.value!, part: 2 };
      await goToNext();
      await wait("--wave-time");
      await show(3, "--celebrate-time");
    } else void goToNext();
  }
  stay();
  change.value = undefined;
}

/** The drawer of a phone hides the tree, so the change waits until it closes. */
watch(
  () => !!change.value && (wide.value || !concept.value),
  isVisible => {
    if (isVisible && change.value?.part === 0) void play();
  }
);

async function goToNext() {
  if (!next.value) return;
  const { id, theme_id } = next.value;
  if (wide.value || theme_id === theme.value) {
    skillTree.value?.show(id, { smooth: !isReduced() });
  } else await visit(next.value);
}

watch(
  concept,
  async (value, old) => {
    if (!wide.value || value?.id === old?.id) return;
    await nextTick();
    if (value) aside.value?.focus({ preventScroll: true });
    else if (old) {
      document
        .querySelector<HTMLElement>(`[data-concept="${old.id}"]`)
        ?.focus({ preventScroll: true });
    }
  },
  { immediate: true }
);
</script>

<style scoped lang="scss">
.concept-panel {
  flex: none;
  border-right: 0;
  border-left: 1px solid var(--line);
}
</style>
