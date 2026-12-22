<template>
  <q-dialog v-model="open" aria-labelledby="condense-title">
    <q-card style="width: 480px">
      <q-card-section>
        <h2 id="condense-title" class="text-h5 q-pb-md">Condense the draft</h2>
        <p>
          The app merges related concepts and keeps their sources. This replaces
          the draft, and you cannot undo it.
        </p>
        <div class="row no-wrap items-end justify-between">
          <span>Maximum number of new concepts</span>
          <strong class="text-h4 q-ml-md">{{ maximum }}</strong>
        </div>
        <div class="q-px-md">
          <q-slider
            v-model="maximum"
            :min="1"
            :max="count - 1"
            thumb-size="30px"
            track-size="10px"
            aria-label="Maximum number of new concepts"
          />
        </div>
        <p class="text-body2 text-secondary">
          The draft has {{ count }} now. This includes the concepts that the
          document only mentions.
        </p>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn v-close-popup outline color="primary" label="Cancel" />
        <q-btn
          v-close-popup
          color="primary"
          label="Condense"
          @click="emit('condense', maximum)"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";

/** Asks for the maximum number of new concepts. The draft has two or more. */
const { count } = defineProps<{ count: number }>();
const emit = defineEmits<{ condense: [maximum: number] }>();
const open = defineModel<boolean>({ required: true });

const maximum = ref(1);
watch(
  () => count,
  value => (maximum.value = Math.max(1, Math.round(value * 0.7))),
  { immediate: true }
);
</script>
