<template>
  <!-- eslint-disable-next-line vue/no-v-html -- The API sends only checked SVG. -->
  <span v-if="svg" class="drawing block" aria-hidden="true" v-html="svg" />
  <span v-else class="text-weight-medium" aria-hidden="true">
    {{ Array.from(title.trim())[0]?.toUpperCase() }}
  </span>
</template>

<script setup lang="ts">
/** A drawing from the API, or the first letter of the title. */
defineProps<{ svg?: string | null | undefined; title: string }>();
</script>
