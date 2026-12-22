<template>
  <q-header>
    <q-toolbar>
      <q-btn
        v-if="back"
        flat
        round
        :to="back"
        :icon="symRoundedArrowBackIosNew"
        :aria-label="backLabel"
      />
      <router-link v-else to="/" aria-label="Skill tree">
        <svg width="44" height="44" viewBox="-9 -9 44 44" class="block">
          <g
            v-for="{ theme, branch, x, y } in logo"
            :key="theme"
            :class="theme"
            fill="none"
            stroke="var(--theme)"
            stroke-width="3.5"
            stroke-linecap="round"
          >
            <path :d="branch" />
            <circle :cx="x" :cy="y" r="1.75" />
          </g>
        </svg>
      </router-link>

      <div class="col ellipsis q-px-sm text-left">
        <h1 class="q-toolbar__title q-pa-none ellipsis">{{ title }}</h1>
        <div v-if="subtitle" class="text-body2 text-secondary ellipsis">
          {{ subtitle }}
        </div>
      </div>

      <nav v-if="$q.screen.gt.sm" class="row q-mr-sm" aria-label="Main">
        <q-btn
          v-for="{ label, to } in links"
          :key="label"
          flat
          :to
          :label
          :class="{ 'text-underline': isCurrent(to) }"
          :aria-current="isCurrent(to) ? 'page' : undefined"
        />
      </nav>
      <slot />
      <q-btn flat round :icon="symRoundedMoreVert" aria-label="Menu">
        <q-menu role="menu" auto-close anchor="bottom right" self="top right">
          <q-list role="none" style="min-width: 220px">
            <template v-if="$slots.menu">
              <slot name="menu" />
              <q-separator />
            </template>
            <template v-if="!$q.screen.gt.sm">
              <q-item
                v-for="{ label, to } in links"
                :key="label"
                clickable
                role="menuitem"
                :to
                :aria-current="isCurrent(to) ? 'page' : undefined"
              >
                <q-item-section>{{ label }}</q-item-section>
              </q-item>
              <q-separator />
            </template>
            <div role="group" aria-label="Appearance">
              <q-item-label header>Appearance</q-item-label>
              <q-item
                v-for="{ value, label, icon } in modes"
                :key="value"
                clickable
                role="menuitemradio"
                :aria-checked="appearance === value"
                @click="appearance = value"
              >
                <q-item-section avatar><q-icon :name="icon" /></q-item-section>
                <q-item-section>{{ label }}</q-item-section>
                <q-item-section v-if="appearance === value" side>
                  <q-icon :name="symRoundedCheck" />
                </q-item-section>
              </q-item>
            </div>
          </q-list>
        </q-menu>
      </q-btn>
    </q-toolbar>
  </q-header>
</template>

<script setup lang="ts">
import {
  symRoundedArrowBackIosNew,
  symRoundedCheck,
  symRoundedContrast,
  symRoundedDarkMode,
  symRoundedLightMode,
  symRoundedMoreVert
} from "@quasar/extras/material-symbols-rounded";
import { computed, watchEffect } from "vue";
import { useRoute, type RouteLocationRaw } from "vue-router";

import { appearance, type Appearance } from "@/composables/appearance";
import { themeClass } from "@/learning";

defineSlots<{
  /** The buttons of the page. */
  default?: () => unknown;
  /** Items for the menu. */
  menu?: () => unknown;
}>();

const APP = "Skill tree";

const {
  title,
  subtitle = "",
  back = undefined,
  backLabel = "Back"
} = defineProps<{
  title: string;
  subtitle?: string | undefined;
  /** The page of the Back button. Without it, the logo is there. */
  back?: RouteLocationRaw;
  backLabel?: string;
}>();

const logo = [
  { theme: themeClass(0), branch: "M11 25c0-7-6-7-6-13", x: 5, y: 9 },
  { theme: themeClass(1), branch: "M13 25V8", x: 13, y: 4.5 },
  { theme: themeClass(3), branch: "M15 25c0-7 6-7 6-13", x: 21, y: 9 }
];

const modes: { value: Appearance; label: string; icon: string }[] = [
  { value: "auto", label: "Same as the system", icon: symRoundedContrast },
  { value: "light", label: "Light", icon: symRoundedLightMode },
  { value: "dark", label: "Dark", icon: symRoundedDarkMode }
];

const route = useRoute();
const links = computed(() => {
  const { subjectId } = route.params;
  return [
    {
      label: "Study",
      to: { name: "study", params: subjectId ? { subjectId } : {} }
    },
    {
      label: "References",
      to: subjectId
        ? { name: "references", params: { subjectId } }
        : { name: "library" }
    }
  ];
});
const isCurrent = (to: { name: string }) => route.name === to.name;

watchEffect(() => {
  document.title = title === APP ? APP : `${title} - ${APP}`;
});
</script>
