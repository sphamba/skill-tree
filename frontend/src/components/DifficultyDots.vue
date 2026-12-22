<template>
  <span
    role="img"
    :aria-label="`Difficulty ${level} of 5`"
    class="flex inline no-wrap items-center dots"
  >
    <i v-for="dot in 5" :key="dot" :class="{ on: dot <= level }" />
  </span>
</template>

<script setup lang="ts">
defineProps<{ level: number }>();
</script>

<style scoped lang="scss">
.dots {
  gap: 3px;
}

i {
  width: 10px;
  height: 10px;
  border: 2px solid var(--outline);
  border-radius: 50%;
}

.on {
  background: var(--q-primary);
  border-color: var(--q-primary);
}
</style>
