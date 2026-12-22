<template>
  <ol class="row no-wrap non-selectable q-pa-none q-ma-none">
    <li
      v-for="(state, index) in states"
      :key="index"
      class="col row flex-center relative-position"
      :aria-current="index === present ? 'step' : undefined"
      :aria-label="`Exercise ${index + 1} of ${states.length}: ${names[state]}`"
    >
      <span
        class="dot row flex-center text-caption text-weight-bold"
        :class="[`dot--${state}`, { 'dot--present': index === present }]"
      >
        <q-icon v-if="state === 'passed'" :name="symRoundedCheck" size="18px" />
        <q-icon
          v-else-if="state === 'failed'"
          :name="symRoundedReplay"
          size="18px"
        />
        <template v-else>{{ index + 1 }}</template>
      </span>
    </li>
  </ol>
</template>

<script setup lang="ts">
import {
  symRoundedCheck,
  symRoundedReplay
} from "@quasar/extras/material-symbols-rounded";

import type { ExerciseState } from "@/session";

/** The progress in a session. It is only a display. */
defineProps<{ states: ExerciseState[]; present: number }>();

const names: Record<ExerciseState, string> = {
  passed: "correct",
  failed: "comes back at the end",
  open: "not done"
};
</script>

<style scoped lang="scss">
li {
  height: 44px;
  list-style: none;

  &:not(:first-child)::before {
    position: absolute;
    right: 50%;
    width: 100%;
    height: 3px;
    background: var(--outline);
    content: "";
  }
}

.dot {
  z-index: 1;
  width: 26px;
  height: 26px;
  background: var(--surface);
  border: 3px solid var(--outline);
  border-radius: 50%;

  &--failed {
    border-color: var(--theme);
  }

  &--passed {
    color: var(--on-theme);
    background: var(--theme);
    border-color: var(--theme);
  }

  &--present {
    outline: 3px solid var(--theme);
    outline-offset: 2px;
  }
}
</style>
