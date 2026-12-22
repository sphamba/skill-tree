<template>
  <q-page class="q-pa-lg text-center">
    <app-header
      title="Lesson"
      :back="{ name: 'tree', params: { subjectId, conceptId } }"
    />
    <p>This page is not available yet.</p>
  </q-page>
</template>

<script setup lang="ts">
import AppHeader from "@/components/AppHeader.vue";

defineProps<{
  subjectId: number;
  conceptId: number;
  page?: number | undefined;
}>();
</script>
