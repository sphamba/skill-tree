<template>
  <!-- eslint-disable vue/no-v-html -- The renderer escapes raw HTML. -->
  <span v-if="inline" v-html="html" />
  <div v-else class="markdown break-word" v-html="html" />
</template>

<script setup lang="ts">
import { computed } from "vue";

import { renderMarkdown } from "@/markdown";

/** Shows Markdown with LaTeX equations. It is safe for text from an LLM or a document. */
const { text, inline = false } = defineProps<{
  text: string;
  /** For one line of text, for example a title. */
  inline?: boolean;
}>();

const html = computed(() => renderMarkdown(text, inline));
</script>
