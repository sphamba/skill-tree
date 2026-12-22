<template>
  <q-page class="q-pa-xl text-center">
    <app-header title="Page not found" />
    <p>This page does not exist.</p>
    <q-btn outline label="Go to the subjects" :to="{ name: 'study' }" />
  </q-page>
</template>

<script setup lang="ts">
import AppHeader from "@/components/AppHeader.vue";
</script>
