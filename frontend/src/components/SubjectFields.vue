<template>
  <q-input
    v-model="title"
    outlined
    autofocus
    label="Name"
    hint="For example: Linear algebra"
    :rules="[value => !!value.trim() || 'Write a name.']"
    lazy-rules
  />
  <q-input
    v-model="description"
    outlined
    autogrow
    label="Description (optional)"
  />
  <q-input
    v-model="language"
    outlined
    label="Language of the lessons"
    :hint="languageHint"
    :rules="[value => !!value.trim() || 'Write a language.']"
    lazy-rules
  />
</template>

<script setup lang="ts">
/** The fields of a form that creates or changes a subject. */
defineProps<{ languageHint: string }>();
const title = defineModel<string>("title", { required: true });
const description = defineModel<string>("description", { required: true });
const language = defineModel<string>("language", { required: true });
</script>
