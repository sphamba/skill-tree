<template>
  <q-btn
    flat
    round
    color="secondary"
    :icon="symRoundedVisibility"
    :aria-label="`Show the pages of ${source.title}`"
    @click="show"
  />
  <source-viewer v-if="used" v-model="open" :reference />
</template>

<script setup lang="ts">
import { symRoundedVisibility } from "@quasar/extras/material-symbols-rounded";
import { computed, ref } from "vue";

import type { Schemas } from "@/api/client";
import type { PageReference } from "@/references";

import SourceViewer from "./SourceViewer.vue";

/** Opens a document at its first page. */
const { source } = defineProps<{ source: Schemas["SourceSummary"] }>();

const open = ref(false);
/** The viewer loads its page immediately, thus it must not exist before the first click. */
const used = ref(false);
const reference = computed<PageReference>(() => ({
  source_id: source.id,
  source_title: source.title,
  page_number: 1,
  boxes: []
}));

function show() {
  used.value = true;
  open.value = true;
}
</script>
