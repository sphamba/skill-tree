<template>
  <q-list role="none">
    <q-item
      v-for="page in mergeByPage(references)"
      :key="`${page.source_id}/${page.page_number}`"
      clickable
      class="q-px-sm"
      @click="show(page, $event)"
    >
      <q-item-section avatar>
        <q-icon :name="symRoundedDescription" />
      </q-item-section>
      <q-item-section>
        <q-item-label class="break-word">{{ page.source_title }}</q-item-label>
        <q-item-label caption>Page {{ page.page_number }}</q-item-label>
      </q-item-section>
    </q-item>
  </q-list>
  <source-viewer
    v-if="selected && origin"
    v-model="open"
    :reference="selected"
    :origin
  />
</template>

<script setup lang="ts">
import { symRoundedDescription } from "@quasar/extras/material-symbols-rounded";
import { ref, shallowRef } from "vue";

import { mergeByPage, type PageReference } from "@/references";

import SourceViewer from "./SourceViewer.vue";

/** The source pages of a text. A click shows the page with the highlighted text. */
defineProps<{ references: PageReference[] }>();

const open = ref(false);
const selected = shallowRef<PageReference>();
const origin = shallowRef<HTMLElement>();

function show(page: PageReference, event: Event) {
  origin.value = event.currentTarget as HTMLElement;
  selected.value = page;
  open.value = true;
}
</script>
