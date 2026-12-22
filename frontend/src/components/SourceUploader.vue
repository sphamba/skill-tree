<template>
  <q-uploader
    ref="uploader"
    url="/api/sources"
    field-name="file"
    multiple
    auto-upload
    no-thumbnails
    :accept="ACCEPT"
    :max-file-size="MAX_FILE_SIZE"
    @rejected="onRejected"
    @uploaded="onUploaded"
    @failed="onFailed"
  >
    <template #header="{ canAddFiles, pickFiles }">
      <div class="row items-center q-gutter-md q-pa-md">
        <q-avatar :icon="symRoundedUpload" size="60px" />
        <div class="col" style="min-width: 220px">
          <h2 class="text-h6">Drop documents here</h2>
          <div class="text-secondary">
            PDF, PNG, JPEG or WebP, 100 MiB maximum
          </div>
        </div>
        <q-btn
          outline
          :disable="!canAddFiles"
          :icon="symRoundedUpload"
          :label="canAddFiles ? 'Select files' : 'Upload in progress'"
          @click="pickFiles"
        >
          <q-uploader-add-trigger />
        </q-btn>
      </div>
    </template>

    <template #list="{ files, removeFile }">
      <q-list separator aria-live="polite">
        <q-item
          v-for="file in files as UploadFile[]"
          :key="file.__key"
          class="q-px-none"
        >
          <q-item-section avatar>
            <q-avatar class="q-avatar--file" :icon="symRoundedDescription" />
          </q-item-section>
          <q-item-section>
            <q-item-label class="text-subtitle1 break-word">
              {{ file.name }}
            </q-item-label>
            <q-item-label caption class="text-body2" aria-live="off">
              Upload: {{ Math.floor(file.__progress * 100) }}%
            </q-item-label>
            <q-linear-progress
              :value="file.__progress"
              :aria-label="`Upload of ${file.name}`"
              class="q-mt-sm theme-3"
            />
          </q-item-section>
          <q-item-section side>
            <q-btn
              flat
              round
              :icon="symRoundedClose"
              :aria-label="`Cancel the upload of ${file.name}`"
              @click="removeFile(file)"
            />
          </q-item-section>
        </q-item>

        <q-item
          v-for="({ name, text, isError }, index) in messages"
          :key="`${index} ${name}`"
          class="q-px-none"
        >
          <q-item-section avatar>
            <q-avatar
              class="q-avatar--file"
              :icon="isError ? symRoundedWarning : symRoundedDescription"
              :text-color="isError ? 'negative' : undefined"
            />
          </q-item-section>
          <q-item-section>
            <q-item-label class="text-subtitle1 break-word">
              {{ name }}
            </q-item-label>
            <div
              class="text-body2"
              :class="isError ? 'text-negative' : 'text-secondary'"
            >
              {{ text }}
            </div>
          </q-item-section>
          <q-item-section side>
            <q-btn
              flat
              round
              :icon="symRoundedClose"
              :aria-label="`Close the message for ${name}`"
              @click="messages.splice(index, 1)"
            />
          </q-item-section>
        </q-item>
      </q-list>
    </template>
  </q-uploader>
</template>

<script setup lang="ts">
import {
  symRoundedClose,
  symRoundedDescription,
  symRoundedUpload,
  symRoundedWarning
} from "@quasar/extras/material-symbols-rounded";
import type { QRejectedEntry, QUploader } from "quasar";
import { ref, useTemplateRef } from "vue";

import type { Schemas } from "@/api/client";
import { useLibraryStore } from "@/stores/library";
import { ACCEPT, failureText, MAX_FILE_SIZE, rejectionText } from "@/uploads";

type Source = Schemas["SourceRead"];
type UploadFile = File & { __key: string; __progress: number };
type UploadEvent = { files: readonly File[]; xhr: XMLHttpRequest };

/** Adds documents to the library. */
const emit = defineEmits<{ uploaded: [source: Source] }>();

const library = useLibraryStore();
const uploader = useTemplateRef<QUploader>("uploader");
const messages = ref<{ name: string; text: string; isError: boolean }[]>([]);

function addMessage(name: string, text: string, isError = true) {
  messages.value.unshift({ name, text, isError });
}

function onRejected(entries: QRejectedEntry[]) {
  for (const { file, failedPropValidation } of entries) {
    addMessage(file.name, rejectionText(failedPropValidation));
  }
}

function onUploaded({ files, xhr }: UploadEvent) {
  uploader.value!.removeUploadedFiles();
  const source: Source = JSON.parse(xhr.responseText);
  const present = library.sources.find(({ id }) => id === source.id);
  if (present) {
    addMessage(
      files[0]!.name,
      `Your library already has this document: “${present.title}”.`,
      false
    );
  } else {
    library.addSource(source);
  }
  emit("uploaded", source);
}

function onFailed({ files, xhr }: UploadEvent) {
  for (const file of files) {
    uploader.value!.removeFile(file);
    addMessage(file.name, failureText(xhr.status, xhr.responseText));
  }
}
</script>
