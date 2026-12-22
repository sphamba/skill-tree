<template>
  <q-page :class="{ row: wide }">
    <app-header title="Skill tree">
      <q-btn
        color="primary"
        :icon="symRoundedAdd"
        :label="wide ? 'New subject' : 'New'"
        :to="{ name: 'new-subject' }"
      />
    </app-header>

    <load-state
      :ready="!!library.data"
      :error="library.error"
      @retry="library.load"
    >
      <div v-if="!library.subjects.length" class="q-pa-xl text-center col">
        <h2 class="text-h5 q-mb-md">You have no subjects yet</h2>
        <p>Create a subject, then select a document to learn from.</p>
        <q-btn
          color="primary"
          :icon="symRoundedAdd"
          label="Create a subject"
          :to="{ name: 'new-subject' }"
        />
      </div>

      <template v-else>
        <section class="side-panel" aria-label="Subjects">
          <div class="q-pa-md">
            <q-input
              v-model="search"
              outlined
              type="search"
              placeholder="Find a subject"
              aria-label="Find a subject"
            >
              <template #prepend><q-icon :name="symRoundedSearch" /></template>
            </q-input>
            <q-select
              v-model="sort"
              borderless
              emit-value
              map-options
              :options="sortOptions"
              prefix="Sort by"
              aria-label="Sort by"
            />
          </div>

          <p v-if="!found.length" class="text-secondary q-px-md" role="status">
            No subject has this name.
          </p>
          <transition-group
            tag="ul"
            name="list"
            :move-class="wide || !selected ? 'list-move' : 'none'"
            class="q-pa-none q-ma-none relative-position"
          >
            <li
              v-for="{ subject, progress } in found"
              :key="subject.id"
              ref="rows"
            >
              <q-item
                class="selectable-item"
                :class="{ 'selectable-item--selected': isSelected(subject) }"
                :to="{
                  name: 'study',
                  params:
                    !wide && isSelected(subject)
                      ? {}
                      : { subjectId: subject.id }
                }"
                :aria-current="wide && isSelected(subject) ? 'true' : undefined"
                :aria-expanded="wide ? undefined : isSelected(subject)"
              >
                <q-item-section avatar>
                  <app-icon
                    :item="subject"
                    :style="subjectColor(subject)"
                    :data-share="`subject-${subject.id}-icon`"
                  />
                </q-item-section>
                <q-item-section>
                  <q-item-label class="text-subtitle1 break-word">
                    <span
                      class="share-title"
                      :data-share="`subject-${subject.id}-title`"
                    >
                      {{ subject.title }}
                    </span>
                  </q-item-label>
                  <q-linear-progress
                    v-if="progress.concepts"
                    :value="progress.ratio"
                    :style="subjectColor(subject)"
                    class="q-mt-sm"
                    :aria-label="`Progress in ${subject.title}`"
                  />
                  <q-item-label v-else caption>No concepts yet</q-item-label>
                </q-item-section>
              </q-item>
              <transition name="rise">
                <subject-details
                  v-if="!wide && isSelected(subject)"
                  :subject
                  class="q-pa-md details"
                />
              </transition>
            </li>
          </transition-group>
        </section>

        <div v-if="wide" class="col q-pa-xl">
          <transition name="rise">
            <subject-details
              v-if="selected"
              :key="selected.id"
              :subject="selected"
              style="max-width: 780px"
            />
          </transition>
          <p v-if="!selected && subjectId">This subject does not exist.</p>
        </div>
      </template>
    </load-state>
  </q-page>
</template>

<script setup lang="ts">
import {
  symRoundedAdd,
  symRoundedSearch
} from "@quasar/extras/material-symbols-rounded";
import { useQuasar } from "quasar";
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";

import type { Schemas } from "@/api/client";
import { subjectColor } from "@/colors";
import AppHeader from "@/components/AppHeader.vue";
import AppIcon from "@/components/AppIcon.vue";
import LoadState from "@/components/LoadState.vue";
import SubjectDetails from "@/components/SubjectDetails.vue";
import { subjectProgress } from "@/learning";
import { useLibraryStore } from "@/stores/library";
import { matches } from "@/text";

type Subject = Schemas["SubjectProgress"];

const { subjectId = undefined } = defineProps<{
  subjectId?: number | undefined;
}>();

const $q = useQuasar();
const wide = computed(() => $q.screen.gt.sm);
const library = useLibraryStore();
void library.load();

const search = ref("");
const sort = ref<"name" | "progress">("name");
const sortOptions = [
  { value: "name", label: "Name" },
  { value: "progress", label: "Progress" }
];

const found = computed(() =>
  library.subjects
    .filter(({ title }) => matches(title, search.value))
    .map(subject => ({ subject, progress: subjectProgress(subject) }))
    .sort(
      (a, b) =>
        (sort.value === "progress" ? b.progress.ratio - a.progress.ratio : 0) ||
        a.subject.title.localeCompare(b.subject.title)
    )
);

/** On a wide screen, the details always show a subject. */
const selected = computed(() =>
  subjectId === undefined && wide.value
    ? found.value[0]?.subject
    : library.subjects.find(({ id }) => id === subjectId)
);
const isSelected = ({ id }: Subject) => id === selected.value?.id;

const rows = useTemplateRef<HTMLElement[]>("rows");
watch(
  () => selected.value?.id,
  async id => {
    if (wide.value || !id) return;
    await nextTick();
    // The details of a different subject closed, so the row can be out of view.
    const index = found.value.findIndex(({ subject }) => subject.id === id);
    rows.value?.[index]?.scrollIntoView({ block: "nearest" });
  }
);
</script>

<style scoped lang="scss">
.details {
  background: var(--page);
}

li {
  scroll-margin-top: var(--header-height);
}
</style>
