<template>
  <p class="text-secondary q-mb-sm">One or more answers are correct.</p>
  <ul v-if="solution" class="q-pa-none q-ma-none column no-wrap gap-md">
    <li
      v-for="(choice, index) in solution"
      :key="index"
      class="choice row no-wrap items-start"
      :class="{
        'choice--correct': choice.correct,
        'choice--wrong': !choice.correct && selected.includes(index),
        [solved ? 'choice--jump' : 'choice--shake']: selected.includes(index)
      }"
    >
      <span class="choice__mark row flex-center">
        <q-icon
          v-if="choice.correct || selected.includes(index)"
          :name="choice.correct ? symRoundedCheck : symRoundedClose"
          size="20px"
          class="draw"
        />
      </span>
      <div class="col">
        <markdown-text :text="choice.text" />
        <div class="text-body2 q-mt-xs">
          <strong>
            {{ choice.correct ? "Correct answer." : "Not a correct answer." }}
            <template v-if="selected.includes(index)">
              You selected it.
            </template>
          </strong>
          <markdown-text
            v-if="choice.explanation"
            :text="choice.explanation"
            class="text-secondary"
          />
        </div>
      </div>
    </li>
  </ul>
  <div v-else role="group" aria-label="Answers" class="column no-wrap gap-md">
    <q-checkbox
      v-for="(choice, index) in choices"
      :key="index"
      v-model="selected"
      :val="index"
      :disable
      class="choice pressable"
      :class="{ 'choice--selected': selected.includes(index) }"
    >
      <markdown-text :text="choice" />
    </q-checkbox>
  </div>
</template>

<script setup lang="ts">
import {
  symRoundedCheck,
  symRoundedClose
} from "@quasar/extras/material-symbols-rounded";

import { computed } from "vue";

import type { Schemas } from "@/api/client";

import MarkdownText from "./MarkdownText.vue";

/** The choices of a question. With a solution, they show which ones are correct. */
const { solution = undefined } = defineProps<{
  choices: string[];
  solution?: Schemas["Choice"][] | undefined;
  disable: boolean;
}>();
const selected = defineModel<number[]>({ required: true });
const solved = computed(() =>
  solution?.every(
    ({ correct }, index) => correct === selected.value.includes(index)
  )
);
</script>

<style scoped lang="scss">
.choice {
  min-height: 60px;
  padding: 14px;
  background: var(--surface);
  border: 2px solid var(--outline);
  border-radius: 14px;
  list-style: none;

  &--jump {
    animation: jump var(--move-time);
  }

  &--shake {
    animation: shake 0.3s;
  }

  &--selected {
    border-color: var(--theme);
    box-shadow: inset 0 0 0 2px var(--theme);
  }

  &__mark {
    flex: none;
    width: 26px;
    height: 26px;
    margin-right: 14px;
    color: var(--page);
    border: 2px solid var(--outline);
    border-radius: 7px;
  }

  &--correct {
    border-color: var(--q-positive);

    .choice__mark {
      background: var(--q-positive);
      border-color: var(--q-positive);
    }
  }

  &--wrong {
    border-color: var(--q-negative);
    border-style: dashed;

    .choice__mark {
      background: var(--q-negative);
      border-color: var(--q-negative);
    }
  }
}
</style>
