<template>
  <q-expansion-item
    label="Progress of each page"
    header-class="text-subtitle1 q-px-sm"
  >
    <div class="q-px-sm q-pb-md">
      <ul class="legend text-body2 q-pt-sm">
        <li v-for="{ state, label, count } in legend" :key="state">
          <i :class="`dot dot--${state}`" />
          {{ label }}: <strong>{{ count }}</strong>
        </li>
      </ul>
      <div class="text-caption text-secondary q-my-sm" aria-hidden="true">
        {{ pointed ?? "Point to a dot to see its page and its state." }}
      </div>
      <div
        role="img"
        :aria-label="`One dot for each of the ${plural(pages.length, 'page')}`"
        @pointerover="showPage"
        @pointerleave="page = undefined"
      >
        <div
          v-for="(states, row) in rows"
          :key="row"
          v-memo="[states]"
          class="line"
        >
          <span class="text-caption text-secondary text-right">
            {{ row * ROW + 1 }}
          </span>
          <div class="dots">
            <i
              v-for="(state, index) in states"
              :key="index"
              :class="`dot dot--${state}`"
              :data-page="row * ROW + index + 1"
            />
          </div>
        </div>
      </div>
    </div>
  </q-expansion-item>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";

import { PAGE_STATES, type PageState } from "@/ingestion";
import { plural } from "@/text";

/** One dot for each page of a document, with the number of pages in each state. */
const { pages } = defineProps<{ pages: string }>();

const ROW = 50;
const rows = computed(() => pages.match(/.{1,50}/g) ?? []);
const legend = computed(() =>
  Object.entries(PAGE_STATES).map(([state, label]) => ({
    state,
    label,
    count: pages.split(state).length - 1
  }))
);

const page = ref<number>();
const pointed = computed(() => {
  const state = page.value && (pages[page.value - 1] as PageState | undefined);
  return state && `Page ${page.value}: ${PAGE_STATES[state]}`;
});
/** A touch also sends this event. */
function showPage({ target }: PointerEvent) {
  const number = (target as HTMLElement).dataset.page;
  if (number) page.value = Number(number);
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
