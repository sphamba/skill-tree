<template>
  <ol
    class="row no-wrap non-selectable relative-position q-pa-none q-ma-none"
    :style="{ '--steps': states.length, '--present': present }"
  >
    <li
      v-for="(state, index) in states"
      :key="index"
      class="col row flex-center relative-position"
      :aria-current="index === present ? 'step' : undefined"
      :aria-label="`Exercise ${index + 1} of ${states.length}: ${names[state]}`"
    >
      <span
        class="dot row flex-center text-caption text-weight-bold"
        :class="`dot--${state}`"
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
ol {
  overflow-x: clip;

  /* The ring moves to the present step. */
  &::after {
    position: absolute;
    width: calc(100% / var(--steps));
    height: 100%;
    background: radial-gradient(
      circle,
      transparent 14.5px,
      var(--theme) 15px 17.5px,
      transparent 18px
    );
    translate: calc(var(--present) * 100%);
    transition: translate var(--move-time) var(--spring);
    content: "";
  }
}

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
  transition:
    color var(--move-time),
    background-color var(--move-time),
    border-color var(--move-time);

  &--failed {
    border-color: var(--theme);
  }

  &--passed {
    color: var(--on-theme);
    background: var(--theme);
    border-color: var(--theme);
    animation: jump var(--move-time);
  }
}
</style>
