<template>
  <slot v-if="ready" />
  <div
    v-else-if="!error"
    class="full-width text-center q-pa-xl loading"
    role="status"
  >
    <q-spinner size="40px" />
    <div class="q-mt-sm">Loading</div>
  </div>
  <div v-if="error" class="full-width q-pa-lg text-center" role="alert">
    <p class="text-negative">
      <q-icon :name="symRoundedWarning" size="sm" /> {{ error }}
    </p>
    <q-btn outline label="Try again" @click="emit('retry')" />
  </div>
</template>

<script setup lang="ts">
import { symRoundedWarning } from "@quasar/extras/material-symbols-rounded";

/** Shows the content when it is ready, and the loading and error states. */
defineProps<{ ready: boolean; error?: string | undefined }>();
const emit = defineEmits<{ retry: [] }>();
</script>

<style scoped>
/* A fast answer comes before the spinner. */
.loading {
  animation: fade-in 0.2s 0.3s backwards;
}
</style>
