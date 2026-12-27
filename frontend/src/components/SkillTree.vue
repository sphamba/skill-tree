<template>
  <div class="skill-tree" :class="{ 'skill-tree--live': live }">
    <q-tabs
      v-if="compact"
      :model-value="shownTheme"
      class="tabs"
      active-class="tab--active"
      no-caps
      outside-arrows
      aria-label="Themes"
      @update:model-value="showTheme"
    >
      <q-tab
        v-for="{ id, title, icon, note, label, color } in coloredThemes"
        :key="id"
        :name="id"
        :style="color"
        :aria-label="label"
      >
        <app-icon :item="{ title, icon }" size="28px" />
        <span class="ellipsis full-width text-caption">{{ title }}</span>
        <span class="text-caption text-weight-bold text-theme">{{ note }}</span>
      </q-tab>
    </q-tabs>

    <div v-if="compact" v-touch-swipe.horizontal="swipe" class="compact-map">
      <tree-map
        ref="map"
        :key="shownTheme ?? 0"
        v-bind="mapProps"
        @select="emit('select', $event)"
        @jump="goTo"
      />
    </div>
    <tree-map
      v-else
      ref="map"
      v-bind="mapProps"
      @select="emit('select', $event)"
    />

    <ul class="row items-center text-body2 legend" aria-label="Legend">
      <li v-for="status in statuses" :key="status" class="row items-center">
        <q-icon
          v-if="STATUS[status].badge"
          :name="STATUS[status].icon"
          size="18px"
          class="q-mr-xs"
        />
        <span
          v-else
          class="q-mr-sm legend-circle"
          :class="{ 'bg-primary': isFilled(status) }"
        />
        {{ STATUS[status].label }}
      </li>
      <li
        v-if="concepts.some(({ strengthen }) => strengthen)"
        class="row items-center"
      >
        <q-icon
          :name="STRENGTHEN.icon"
          size="18px"
          color="primary"
          class="q-mr-xs"
        />
        {{ STRENGTHEN.label }}
      </li>
      <li v-if="concepts.some(({ failed }) => failed)" class="row items-center">
        <q-icon
          :name="FAILED.icon"
          size="18px"
          color="negative"
          class="q-mr-xs"
        />
        {{ FAILED.label }}
      </li>
      <li class="row items-center">
        <span class="q-mr-sm legend-line" />Parent, same theme
      </li>
      <li class="row items-center">
        <span class="q-mr-sm legend-line legend-line--dotted" />Prerequisite,
        other theme
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { useQuasar } from "quasar";
import { computed, onMounted, ref, useTemplateRef, watch } from "vue";

import { themeColor } from "@/colors";
import {
  FAILED,
  isFilled,
  STATUS,
  STRENGTHEN,
  type Key,
  type TreeChange,
  type TreeConcept,
  type TreeTheme
} from "@/tree";

import AppIcon from "./AppIcon.vue";
import TreeMap from "./TreeMap.vue";

/**
 * The concepts of a subject or of a draft, from top to bottom. A small screen shows one
 * theme at a time. The lists can change while the tree is on the screen.
 */
const {
  themes,
  concepts,
  selected = undefined,
  next = undefined,
  change = undefined
} = defineProps<{
  themes: TreeTheme[];
  concepts: TreeConcept[];
  /** The concept with a ring and highlighted lines. */
  selected?: Key | undefined;
  /** The concept to learn next. The tree starts there. */
  next?: Key | undefined;
  /** The change that the tree shows now. */
  change?: TreeChange | undefined;
}>();
const emit = defineEmits<{ select: [id: Key] }>();
/** The theme on a small screen. */
const theme = defineModel<Key | undefined>("theme");

const $q = useQuasar();
const compact = computed(() => !$q.screen.gt.sm);
const shownThemes = computed(() =>
  change?.part === 0 ? change.before.themes : themes
);
const coloredThemes = computed(() =>
  shownThemes.value.map((item, index) => ({
    ...item,
    label: [item.title, themes[index]?.note].filter(Boolean).join(". "),
    color: themeColor(index)
  }))
);
const colors = computed(
  () => new Map(coloredThemes.value.map(({ id, color }) => [id, color]))
);
const statuses = computed(() =>
  (Object.keys(STATUS) as (keyof typeof STATUS)[]).filter(status =>
    concepts.some(concept => concept.status === status)
  )
);

const themeOf = (id: Key | undefined) =>
  concepts.find(concept => concept.id === id)?.theme;
const shownTheme = computed(
  () =>
    themeOf(selected) ??
    themes.find(({ id }) => id === theme.value)?.id ??
    themeOf(next) ??
    themes[0]?.id
);
/** The user went to this concept, but did not open it. */
const visited = ref<Key>();

const mapThemes = computed(() =>
  compact.value
    ? coloredThemes.value.filter(({ id }) => id === shownTheme.value)
    : coloredThemes.value
);
const mapProps = computed(() => ({
  themes: mapThemes.value,
  concepts,
  colors: colors.value,
  current: selected ?? visited.value,
  selected,
  next,
  change
}));

/** Only the concepts that come after the first picture of the tree appear slowly. */
const live = ref(false);
onMounted(() => requestAnimationFrame(() => (live.value = true)));

const map = useTemplateRef("map");

function goTo(id: Key) {
  visited.value = id;
  theme.value = themeOf(id);
  map.value?.show(id, { focus: true, smooth: true });
}
const show: InstanceType<typeof TreeMap>["show"] = (id, options) =>
  !!map.value?.show(id, options);
defineExpose({ goTo, show });

watch(map, shown => {
  if (!shown) return;
  if (visited.value !== undefined && shown.show(visited.value, { focus: true }))
    return;
  const target = selected ?? next;
  if (target === undefined || !shown.show(target)) shown.showTop();
});
watch(
  () => selected,
  id => {
    if (id === undefined) return;
    visited.value = undefined;
    map.value?.show(id, { onlyIfHidden: true, smooth: true });
  },
  { flush: "post" }
);

function showTheme(id: Key) {
  visited.value = undefined;
  theme.value = id;
}

function swipe({ direction }: { direction?: string }) {
  const index = themes.findIndex(({ id }) => id === shownTheme.value);
  const target = themes[index + (direction === "left" ? 1 : -1)];
  if (target) showTheme(target.id);
}
</script>

<style scoped lang="scss">
/* The map keeps its own place when it changes. */
.skill-tree {
  overflow-anchor: none;
}

.tabs {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--page);
  border-bottom: 1px solid var(--line);
}

.q-tab {
  flex: 1 0 84px;
  max-width: 128px;
  min-height: 78px;
  padding: 4px 6px 0;
  border: 2px solid transparent;
  border-bottom-width: 6px;
  border-radius: $generic-border-radius;
  transition:
    scale var(--press-time) var(--spring),
    color 0.3s,
    background-color 0.3s,
    border-color 0.3s;

  :deep(.q-tab__content) {
    width: 100%;
    min-width: 0;
  }

  :deep(.q-tab__indicator) {
    display: none;
  }
}

.tab--active {
  background: var(--surface);
  border-color: var(--theme);
}

.compact-map {
  min-height: calc(100dvh - 240px);
}

.legend {
  gap: 6px 20px;
  margin: 0;
  padding: 8px 24px;
  background: var(--page);
  border-top: 1px solid var(--line);
  list-style: none;

  @media (min-width: $breakpoint-md-min) {
    position: sticky;
    bottom: 0;
  }
}

.legend-circle {
  width: 16px;
  height: 16px;
  border: 3px solid var(--q-primary);
  border-radius: 50%;
}

.legend-line {
  width: 26px;
  border-top: 4px solid currentColor;

  &--dotted {
    border-top-style: dotted;
  }
}
</style>
