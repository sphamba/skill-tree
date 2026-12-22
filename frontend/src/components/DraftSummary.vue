<template>
  <div>
    <section
      v-if="details.error && details.step === 'review'"
      class="q-mb-md text-negative break-word"
    >
      <q-icon :name="symRoundedWarning" size="xs" /> {{ details.error }}
    </section>

    <section v-if="details.failed_pages.length" class="q-mb-md failed">
      <h3 class="text-subtitle1 text-negative">
        <q-icon :name="symRoundedWarning" size="sm" />
        {{ plural(details.failed_pages.length, "page") }} failed
      </h3>
      <ul>
        <li
          v-for="{ page_number, error } in details.failed_pages"
          :key="page_number"
          class="break-word"
        >
          <strong>Page {{ page_number }}.</strong> {{ error }}
        </li>
      </ul>
      <q-btn
        v-if="details.step === 'review'"
        outline
        :icon="symRoundedReplay"
        :label="
          details.failed_pages.length === 1
            ? 'Read the page again'
            : 'Read the pages again'
        "
        :loading="busy"
        @click="emit('resume')"
      />
      <p v-else class="text-body2 text-secondary">
        You can read the failed pages again when the draft is ready.
      </p>
    </section>

    <dl v-if="view.concepts.length" class="numbers">
      <div v-for="[label, count] in numbers" :key="label">
        <dt class="text-body2">{{ label }}</dt>
        <dd class="text-h4">{{ count }}</dd>
      </div>
    </dl>

    <template v-for="{ title, note, items, opened } in lists" :key="title">
      <template v-if="items.length">
        <q-separator />
        <q-expansion-item
          :default-opened="opened"
          :label="title"
          header-class="text-subtitle1 q-px-sm"
        >
          <p v-if="note" class="q-px-sm text-body2 text-secondary">
            {{ note }}
          </p>
          <q-list role="none" class="q-pb-md">
            <q-item
              v-for="{ concept, caption } in items"
              :key="concept.id"
              v-ripple
              clickable
              tag="button"
              type="button"
              class="full-width text-left q-px-sm item"
              @click="emit('select', concept.id)"
            >
              <q-item-section avatar>
                <app-icon
                  :item="concept"
                  size="36px"
                  :class="colors.get(concept.theme)"
                />
              </q-item-section>
              <q-item-section>
                <q-item-label class="break-word">
                  {{ concept.title }}
                </q-item-label>
                <q-item-label caption>{{ caption }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-icon :name="symRoundedChevronRight" size="sm" />
              </q-item-section>
            </q-item>
          </q-list>
        </q-expansion-item>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import {
  symRoundedChevronRight,
  symRoundedReplay,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";
import { computed } from "vue";

import type { Schemas } from "@/api/client";
import { draftChanges, type DraftView } from "@/draft";
import { themeClass } from "@/learning";
import { plural } from "@/text";
import type { Key } from "@/tree";

import AppIcon from "./AppIcon.vue";

/** The numbers and the changes of a draft, and the pages that failed. */
const { details, view } = defineProps<{
  details: Schemas["IngestionDetails"];
  view: DraftView;
  busy: boolean;
}>();
const emit = defineEmits<{ select: [id: Key]; resume: [] }>();

const changes = computed(() => draftChanges(view, details));
const colors = computed(
  () => new Map(view.themes.map(({ id }, index) => [id, themeClass(index)]))
);
const numbers = computed(() => [
  ["New concepts", changes.value.new.length] as const,
  ["Changed concepts", changes.value.changed.length] as const,
  ["New themes", Object.keys(details.draft.themes).length] as const,
  ["Exercises from the document", details.draft.exercises.length] as const,
  ["Concepts only mentioned", changes.value.mentioned.length] as const
]);
const lists = computed(() => [
  {
    title: "Changed concepts",
    items: changes.value.changed,
    opened: true
  },
  { title: "New concepts", items: changes.value.new, opened: false },
  {
    title: "Mentioned, but not explained",
    note: "The app writes a lesson for these concepts only if you request it.",
    items: changes.value.mentioned,
    opened: false
  }
]);
</script>

<style scoped lang="scss">
.failed {
  padding: 14px;
  border: 2px solid var(--q-negative);
  border-radius: $generic-border-radius;

  ul {
    max-height: 240px;
    margin: 8px 0 12px;
    padding: 0;
    overflow-y: auto;
    list-style: none;
  }
}

.numbers {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin: 0 0 16px;

  div {
    display: flex;
    flex-direction: column-reverse;
    justify-content: flex-end;
  }

  dd {
    margin: 0;
  }
}

.item {
  color: inherit;
  font: inherit;
  background: none;
  border: 0;
}
</style>
