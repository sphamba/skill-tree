<template>
  <q-page class="column flex-center q-gutter-md">
    <h1 class="text-h4">Skill tree</h1>
    <p role="status">{{ messages[health.state] }}</p>
    <q-btn
      v-if="health.state !== 'ok'"
      color="primary"
      label="Try again"
      no-caps
      :loading="health.state === 'loading'"
      @click="health.check"
    />
  </q-page>
</template>

<script setup lang="ts">
import { useHealthStore } from "@/stores/health";

const messages = {
  loading: "The system check is in progress.",
  ok: "The system operates correctly.",
  "database-unavailable": "The database is not available.",
  "backend-unreachable": "The backend is not reachable."
};

const health = useHealthStore();
void health.check();
</script>
