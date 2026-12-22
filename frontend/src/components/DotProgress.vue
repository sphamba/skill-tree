<template>
  <q-expansion-item :label header-class="text-subtitle1 q-px-sm">
    <div class="q-px-sm q-pb-md">
      <ul class="legend text-body2 q-pt-sm" :class="{ 'legend--wide': titled }">
        <li v-for="{ state, name, count } in legend" :key="state">
          <i :class="`dot dot--${state}`" />
          {{ name }}: <strong>{{ count }}</strong>
        </li>
      </ul>
      <div
        class="text-caption text-secondary q-my-sm"
        :class="{ 'two-lines ellipsis-2-lines': titled }"
        aria-hidden="true"
      >
        {{ (dot !== undefined && describe(dot)) || hint }}
      </div>
      <div
        role="img"
        :aria-label="summary"
        @pointerover="showDot"
        @pointerleave="dot = undefined"
      >
        <div
          v-for="{ title, states: letters, start } in rows"
          :key="start"
          v-memo="[title, letters, start]"
          :class="titled ? 'q-mb-md' : 'line'"
        >
          <div v-if="titled" class="text-body2 break-word q-mb-xs">
            {{ title }}
          </div>
          <span v-else class="text-caption text-secondary text-right">
            {{ title }}
          </span>
          <div class="dots" :class="{ 'dots--large': titled }">
            <i
              v-for="(state, index) in letters"
              :key="index"
              :class="`dot dot--${state}`"
              :data-dot="start + index"
            />
          </div>
        </div>
      </div>
    </div>
  </q-expansion-item>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";

/** One dot for each item, with the number of items in each state. */
const { names, lines } = defineProps<{
  label: string;
  /** The name of each state. The key is one of the letters of PAGE_STATES. */
  names: Record<string, string>;
  /** Each letter of `states` is one dot. */
  lines: { title: string; states: string }[];
  /** The titles are above large dots, not to the left of small ones. */
  titled?: boolean;
  summary: string;
  hint: string;
  /** The text for a dot. The first dot of the first line has the index 0. */
  describe: (index: number) => string | undefined;
}>();

const rows = computed(() => {
  let next = 0;
  return lines.map(line => {
    const start = next;
    next += line.states.length;
    return { ...line, start };
  });
});
const legend = computed(() => {
  const all = lines.map(({ states }) => states).join("");
  return Object.entries(names).map(([state, name]) => ({
    state,
    name,
    count: all.split(state).length - 1
  }));
});

const dot = ref<number>();
/** A touch also sends this event. */
function showDot({ target }: PointerEvent) {
  const index = (target as HTMLElement).dataset.dot;
  if (index) dot.value = Number(index);
}
</script>

<style scoped lang="scss">
.legend {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(130px, 1fr));
  gap: 4px 12px;
  padding-left: 0;
  margin: 0;
  list-style: none;

  &--wide {
    grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
  }
}

.line {
  display: flex;
  gap: 8px;
  margin-bottom: 6px;

  > span {
    flex: 0 0 26px;
    line-height: 12px;
  }
}

.dots {
  display: grid;
  flex: 1;
  grid-template-columns: repeat(25, minmax(0, 14px));

  &--large {
    grid-template-columns: repeat(auto-fill, 22px);
    gap: 4px;
  }
}

/* The dots stay in place when a long title appears. */
.two-lines {
  min-height: 2.8em;
}

/* The border is a part of the area to point to. */
.dot {
  display: inline-block;
  aspect-ratio: 1;
  background: currentColor padding-box;
  border: 1px solid transparent;
  border-radius: 50%;

  .legend & {
    width: 13px;
    vertical-align: -2px;
  }

  &--w {
    color: var(--outline);
    background: border-box
      radial-gradient(
        closest-side,
        transparent calc(100% - 2px),
        currentColor calc(100% - 1.5px) calc(100% - 0.5px),
        transparent
      );
  }

  &--c {
    color: var(--q-secondary);
    background: border-box
      radial-gradient(closest-side, currentColor 50%, transparent 58%);
  }

  &--p {
    color: var(--q-info);
    background: border-box
      radial-gradient(
        closest-side,
        transparent calc(100% - 3.5px),
        currentColor calc(100% - 3px) calc(100% - 0.5px),
        transparent
      );
  }

  &--r {
    color: var(--q-info);
  }

  &--d {
    color: var(--q-positive);
    border-radius: 25%;
  }

  &--f {
    color: var(--q-negative);
    clip-path: polygon(
      20% 5%,
      50% 35%,
      80% 5%,
      95% 20%,
      65% 50%,
      95% 80%,
      80% 95%,
      50% 65%,
      20% 95%,
      5% 80%,
      35% 50%,
      5% 20%
    );
  }
}
</style>
