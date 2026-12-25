<template>
  <q-btn
    v-for="{ name, icon, change } in buttons"
    :key="name"
    flat
    :round="$q.screen.xs"
    :disable="disable || !strokes.length"
    :icon
    :label="$q.screen.xs ? undefined : name"
    :aria-label="name"
    @click="change"
  />
</template>

<script setup lang="ts">
import {
  symRoundedDelete,
  symRoundedUndo
} from "@quasar/extras/material-symbols-rounded";

import type { Stroke } from "@/drawing";

/** The buttons that remove lines. On a phone, they have only icons. */
defineProps<{ disable: boolean }>();
const strokes = defineModel<Stroke[]>({ required: true });

const buttons = [
  {
    name: "Undo",
    icon: symRoundedUndo,
    change: () => (strokes.value = strokes.value.slice(0, -1))
  },
  {
    name: "Clear",
    icon: symRoundedDelete,
    change: () => (strokes.value = [])
  }
];
</script>
