<template>
  <q-input
    v-model="search"
    outlined
    class="q-mb-sm"
    type="search"
    placeholder="Find a document"
    aria-label="Find a document"
  >
    <template #prepend><q-icon :name="symRoundedSearch" /></template>
  </q-input>

  <p v-if="!found.length" class="text-secondary q-py-lg" role="status">
    {{
      sources.length
        ? "No document has this name."
        : "Your library has no documents."
    }}
  </p>
  <transition-group
    v-else
    tag="ul"
    name="list"
    class="q-list q-list--separator q-pa-none q-ma-none relative-position"
  >
    <li
      v-for="source in found"
      :key="source.id"
      class="q-item-type row no-wrap items-center"
      :style="{ borderColor: 'var(--line)' }"
    >
      <q-item
        :tag="isSelectable(source) ? 'label' : 'div'"
        :tabindex="-1"
        class="col q-px-none q-py-sm"
      >
        <q-item-section v-if="hasRadios" side class="q-pr-xs">
          <q-radio
            v-if="isSelectable(source)"
            v-model="selected"
            :val="source.id"
            :aria-label="source.title"
          />
          <div v-else style="width: 44px" />
        </q-item-section>
        <q-item-section v-if="$q.screen.gt.xs" avatar>
          <q-avatar class="q-avatar--file" :icon="kindIcon(source)" />
        </q-item-section>
        <q-item-section>
          <q-item-label class="text-subtitle1 break-word">
            {{ source.title }}
          </q-item-label>
          <q-item-label caption>
            {{ pagesText(source) }}<slot name="caption" :source />
          </q-item-label>
          <slot name="details" :source />
        </q-item-section>
      </q-item>
      <source-view-button :source />
      <slot name="action" :source />
    </li>
  </transition-group>
</template>

<script setup lang="ts">
import {
  symRoundedDescription,
  symRoundedImage,
  symRoundedSearch
} from "@quasar/extras/material-symbols-rounded";
import { computed, ref } from "vue";

import type { Schemas } from "@/api/client";
import { matches } from "@/text";

import SourceViewButton from "./SourceViewButton.vue";

type Source = Schemas["SourceSummary"];

/** Documents with a search field. The user can select one that is selectable. */
const { sources, isSelectable = () => true } = defineProps<{
  sources: Source[];
  isSelectable?: (source: Source) => boolean;
}>();
const selected = defineModel<number | undefined>();

const search = ref("");
const found = computed(() =>
  sources.filter(({ title }) => matches(title, search.value))
);

const hasRadios = computed(() => sources.some(isSelectable));

const kindIcon = ({ kind }: Source) =>
  kind === "image" ? symRoundedImage : symRoundedDescription;

function pagesText({ kind, pages }: Source) {
  if (kind === "image") return "Image";
  if (!pages) return "Not read yet";
  return pages === 1 ? "1 page" : `${pages} pages`;
}
</script>
