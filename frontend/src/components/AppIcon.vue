<template>
  <q-avatar :class="{ 'q-avatar--outlined': item.icon }">
    <app-drawing
      :svg="item.icon"
      :title="item.title"
      :style="item.icon ? 'width: 68%' : ''"
    />
  </q-avatar>
</template>

<script setup lang="ts">
import AppDrawing from "./AppDrawing.vue";

/** The round icon of a subject, theme or concept. A theme color as its style gives the color. */
defineProps<{ item: { title: string; icon?: string | null | undefined } }>();
</script>
