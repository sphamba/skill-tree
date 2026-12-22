<template>
  <div class="note">
    It is easier to learn first:
    <template v-for="({ id, title }, index) in concepts" :key="id">
      <template v-if="index">, </template>
      <router-link
        :to="{ name: 'lesson', params: { subjectId, conceptId: id } }"
        >{{ title }}</router-link
      >
    </template>
  </div>
</template>

<script setup lang="ts">
import type { Schemas } from "@/api/client";

/** Links to the lessons of the required concepts that the learner did not complete. */
defineProps<{ subjectId: number; concepts: Schemas["ConceptNode"][] }>();
</script>
