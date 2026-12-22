<template>
  <q-page class="q-pa-lg text-center">
    <app-header
      title="Ingestion"
      :back="{ name: 'references', params: { subjectId } }"
    />
    <p>This page is not available yet.</p>
  </q-page>
</template>

<script setup lang="ts">
import AppHeader from "@/components/AppHeader.vue";

defineProps<{ subjectId: number; ingestionId: number }>();
</script>
