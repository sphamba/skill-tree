<template>
  <q-page class="q-pa-md" @dragover.prevent @drop.prevent>
    <app-header
      title="New subject"
      :back="{ name: 'study' }"
      back-label="Back to the subjects"
    />
    <q-stepper
      :model-value="step"
      flat
      alternative-labels
      class="q-mx-auto"
      style="max-width: 720px"
    >
      <q-step :name="1" :prefix="1" title="Subject" :done="step > 1">
        <q-form id="subject-form" class="q-gutter-y-md" @submit="goTo(2)">
          <h2 class="text-h5">Describe the subject</h2>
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
            hint="The document can have a different language."
            :rules="[value => !!value.trim() || 'Write a language.']"
            lazy-rules
          />
        </q-form>
      </q-step>

      <q-step :name="2" :prefix="2" title="Document" :done="step > 2">
        <h2 tabindex="-1" class="text-h5 q-mb-sm" @vue:mounted="focusHeading">
          Select the first document
        </h2>
        <p class="text-secondary">
          The app reads one document at a time. You can add more documents
          later.
        </p>
        <load-state
          :ready="!!library.data"
          :error="library.error"
          @retry="library.load"
        >
          <source-uploader class="q-mb-md" @uploaded="sourceId = $event.id" />
          <source-list v-model="sourceId" :sources />
        </load-state>
      </q-step>

      <q-step :name="3" :prefix="3" title="Start">
        <h2 tabindex="-1" class="text-h5 q-mb-md" @vue:mounted="focusHeading">
          Start to read
        </h2>
        <p class="break-word">
          The app reads “{{ source?.title }}” for the subject “{{
            title.trim()
          }}”.
        </p>
        <ol class="q-pl-lg q-gutter-y-sm">
          <li>
            <b>The app reads the pages.</b> This can take some minutes. You can
            close the app.
          </li>
          <li>
            <b>You examine the draft.</b> It shows the themes and concepts, and
            the pages that they come from.
          </li>
          <li><b>You approve or reject the full draft.</b></li>
          <li><b>The app writes the lessons and the missing exercises.</b></li>
        </ol>
      </q-step>

      <template #navigation>
        <q-stepper-navigation class="row justify-end gap-md">
          <q-btn
            v-if="step > 1"
            outline
            label="Back"
            class="q-mr-auto"
            :disable="saving"
            @click="router.back()"
          />
          <q-btn
            v-if="step === 1"
            color="primary"
            type="submit"
            form="subject-form"
            label="Next"
          />
          <template v-else-if="step === 2">
            <q-btn
              flat
              label="Create without a document"
              :loading="saving"
              @click="create"
            />
            <q-btn
              color="primary"
              label="Next"
              :disable="!source || saving"
              @click="goTo(3)"
            />
          </template>
          <q-btn
            v-else
            color="primary"
            :icon="symRoundedPlayArrow"
            label="Start to read"
            :loading="saving"
            @click="create"
          />
        </q-stepper-navigation>
      </template>
    </q-stepper>
  </q-page>
</template>

<script setup lang="ts">
import { symRoundedPlayArrow } from "@quasar/extras/material-symbols-rounded";
import { computed, ref, watch, type VNode } from "vue";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
  type RouteLocationRaw
} from "vue-router";

import { api, notifyError } from "@/api/client";
import AppHeader from "@/components/AppHeader.vue";
import LoadState from "@/components/LoadState.vue";
import SourceList from "@/components/SourceList.vue";
import SourceUploader from "@/components/SourceUploader.vue";
import { useLibraryStore } from "@/stores/library";

const route = useRoute();
const router = useRouter();
const library = useLibraryStore();
void library.load();

const step = ref(1);
const title = ref("");
const description = ref("");
const language = ref("English");
const sourceId = ref<number>();
const sources = computed(() => library.sources.toReversed());
const source = computed(() =>
  library.sources.find(({ id }) => id === sourceId.value)
);

const goTo = (target: number) => router.push({ query: { step: target } });
/** The step is in the URL for the Back button of the browser. An empty form starts again. */
watch(
  () => route.query.step,
  target => {
    if (target && !(title.value.trim() && language.value.trim())) {
      void router.replace({ query: {} });
    } else {
      step.value = Number(target ?? 1);
    }
  },
  { immediate: true }
);

function focusHeading({ el }: VNode) {
  window.scrollTo({ top: 0 });
  (el as HTMLElement).focus({ preventScroll: true });
}

const saving = ref(false);

onBeforeRouteUpdate(() => !saving.value);
onBeforeRouteLeave(() => !saving.value);

/** Removes the steps from the browser history, so that Back does not open an empty form. */
function leaveFor(page: RouteLocationRaw) {
  window.addEventListener("popstate", () => router.replace(page), {
    once: true
  });
  router.go(1 - step.value);
}

/** The app creates the subject at the end, so that Back can change all fields. */
async function create() {
  saving.value = true;
  let next: RouteLocationRaw | undefined;
  try {
    const { id } = await api("post", "/api/subjects", {
      body: {
        title: title.value.trim(),
        description: description.value.trim(),
        language: language.value.trim()
      }
    });
    const subjectId = id!;
    next = { name: "study", params: { subjectId } };
    if (step.value === 3) {
      // If this fails, the user selects the document again for the new subject.
      next = { name: "references", params: { subjectId } };
      const ingestion = await api("post", "/api/ingestions", {
        body: { subject_id: subjectId, source_id: sourceId.value! }
      });
      next = {
        name: "ingestion",
        params: { subjectId, ingestionId: ingestion.id }
      };
    }
  } catch (error) {
    notifyError(error);
  }
  saving.value = false;
  if (next) leaveFor(next);
}
</script>
