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
      <router-link v-else to="/" style="color: inherit" aria-label="Skill tree">
        <svg
          width="44"
          height="44"
          viewBox="-13 -13 90 90"
          fill="currentColor"
          stroke="currentColor"
          stroke-linecap="round"
          class="block"
        >
          <g stroke="none">
            <circle cx="32" cy="11" r="8" />
            <circle cx="22.5" cy="27.5" r="8" />
            <circle cx="41.5" cy="27.5" r="8" />
            <circle cx="13" cy="44" r="8" />
            <circle cx="32" cy="44" r="8" />
          </g>
          <circle cx="51" cy="44" r="6" fill="none" stroke-width="4" />
          <path d="M32 50V60" stroke-width="6" />
        </svg>
      </router-link>

      <app-icon
        v-if="icon"
        :item="icon"
        :size="$q.screen.gt.sm ? '40px' : '32px'"
        class="q-ml-xs"
        :data-share="`${share}-icon`"
      />
      <div class="col ellipsis q-px-sm text-left">
        <h1 class="q-toolbar__title q-pa-none">
          <span class="share-title ellipsis" :data-share="`${share}-title`">
            {{ title }}
          </span>
        </h1>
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
        <q-menu
          role="menu"
          auto-close
          anchor="bottom right"
          self="top right"
          style="transform-origin: top right"
        >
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

import AppIcon from "./AppIcon.vue";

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
  icon = undefined,
  share = "page",
  back = undefined,
  backLabel = "Back"
} = defineProps<{
  title: string;
  subtitle?: string | undefined;
  icon?: InstanceType<typeof AppIcon>["$props"]["item"] | undefined;
  /** The name of the icon and the title in the animation between two pages. */
  share?: string;
  /** The page of the Back button. Without it, the logo is there. */
  back?: RouteLocationRaw;
  backLabel?: string;
}>();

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
