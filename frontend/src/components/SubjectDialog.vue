<template>
  <q-dialog
    ref="dialogRef"
    aria-labelledby="subject-title"
    @hide="onDialogHide"
  >
    <q-card style="width: 560px">
      <q-form @submit="save">
        <q-card-section class="q-gutter-y-md">
          <h2 id="subject-title" class="text-h5">Edit the subject</h2>
          <subject-fields
            v-model:title="title"
            v-model:description="description"
            v-model:language="language"
            language-hint="A change applies only to new texts."
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn v-close-popup outline color="primary" label="Cancel" />
          <q-btn color="primary" type="submit" label="Save" :loading="saving" />
        </q-card-actions>
      </q-form>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { useDialogPluginComponent } from "quasar";
import { ref } from "vue";

import { api, notifyError, type Schemas } from "@/api/client";

import SubjectFields from "./SubjectFields.vue";

/** Changes the details of a subject. */
const { subject } = defineProps<{ subject: Schemas["SubjectProgress"] }>();
defineEmits({ ...useDialogPluginComponent.emitsObject });
const { dialogRef, onDialogHide, onDialogOK } = useDialogPluginComponent();

const title = ref(subject.title);
const description = ref(subject.description);
const language = ref(subject.language);

const saving = ref(false);
async function save() {
  saving.value = true;
  try {
    await api("put", "/api/subjects/{subject_id}", {
      path: { subject_id: subject.id },
      body: {
        title: title.value.trim(),
        description: description.value.trim(),
        language: language.value.trim()
      }
    });
    onDialogOK();
  } catch (error) {
    notifyError(error);
  }
  saving.value = false;
}
</script>
