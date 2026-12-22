<template>
  <q-layout view="hHh Lpr fFf">
    <q-page-container>
      <router-view v-slot="{ Component, route }">
        <component :is="Component" :key="pageKey(route)" />
      </router-view>
    </q-page-container>
  </q-layout>
</template>

<script setup lang="ts">
import { useAppearance } from "@/composables/appearance";
import { pageKey } from "@/router/routes";

useAppearance();
</script>
