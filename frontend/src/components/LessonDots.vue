<template>
  <nav ref="nav" class="dots row no-wrap" aria-label="Pages of the lesson">
    <router-link
      v-for="number in pages"
      :key="number"
      class="row flex-center relative-position"
      :class="{ done: number < present }"
      :to="{ params: { page: number } }"
      :aria-label="`Page ${number} of ${pages}`"
      :aria-current="number === present ? 'page' : undefined"
    >
      <span class="dot pressable row flex-center text-caption text-weight-bold">
        {{ number }}
      </span>
    </router-link>
  </nav>
</template>

<script setup lang="ts">
import { onMounted, useTemplateRef, watch } from "vue";

/** Links to the pages of a lesson. They scroll if the screen is too narrow. */
const { present } = defineProps<{ pages: number; present: number }>();

const nav = useTemplateRef("nav");
function showPresent() {
  const dot = nav.value!.children[present - 1] as HTMLElement | undefined;
  if (!dot) return;
  nav.value!.scrollTo({
    left: dot.offsetLeft - (nav.value!.clientWidth - dot.offsetWidth) / 2,
    behavior: "smooth"
  });
}
onMounted(showPresent);
watch(() => present, showPresent);
</script>

<style scoped lang="scss">
.dots {
  position: relative;
  flex: 1 1 0;
  max-width: 520px;
  min-width: 0;
  overflow-x: auto;
  scrollbar-width: none;
}

a {
  flex: 1 0 44px;
  height: 46px;
  color: inherit;
  text-decoration: none;

  &:not(:first-child)::before {
    position: absolute;
    right: 50%;
    width: 100%;
    height: 3px;
    background: var(--outline);
    transition:
      height var(--move-time) var(--spring),
      background-color var(--move-time);
    content: "";
  }

  &.done + a::before {
    height: 8px;
    background: var(--theme);
  }

  &:focus-visible {
    outline-offset: -3px;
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
    width var(--move-time) var(--spring),
    height var(--move-time) var(--spring),
    border var(--move-time),
    color var(--move-time),
    background-color var(--move-time);

  .done & {
    color: var(--on-theme);
    background: var(--theme);
    border-color: var(--theme);
  }

  [aria-current] & {
    width: 36px;
    height: 36px;
    border: 5px solid var(--theme);
  }
}
</style>
