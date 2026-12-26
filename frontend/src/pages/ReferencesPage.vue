<template>
  <q-page :style-fn="pageStyle" @dragover.prevent @drop.prevent>
    <app-header
      title="References"
      :subtitle="subject?.title"
      :back="{ name: 'study', params: subjectId ? { subjectId } : {} }"
      back-label="Back to the subjects"
    />

    <page-content class="q-pa-md">
      <div class="q-mx-auto" style="max-width: 860px">
        <load-state
          :ready="!!library.data"
          :error="library.error"
          @retry="library.load"
        >
          <p v-if="subjectId && !subject">This subject does not exist.</p>
          <source-uploader class="q-mb-lg" @uploaded="selected = $event.id" />

          <h2 class="text-h5 q-mb-xs">Your library</h2>
          <p class="text-secondary">
            All subjects share these documents.
            {{
              !subject
                ? "To read a document, open the references of a subject."
                : open
                  ? ""
                  : "Select a document that is not in this subject. The app reads it and adds its concepts."
            }}
          </p>
          <source-list
            v-model="selected"
            :sources
            :is-selectable="isSelectable"
          >
            <template #caption="{ source }">
              <template v-if="source.subject_ids.length">
                - Used in {{ subjectTitles(source) }}
              </template>
            </template>
            <template v-if="subject" #details="{ source }">
              <ingestion-status
                v-if="open?.source_id === source.id"
                :key="open.id"
                :ingestion="open"
                class="self-start q-mt-sm"
              />
              <q-item-label
                v-else
                caption
                :class="{ 'text-positive': status(source) === 'included' }"
              >
                <q-icon :name="statuses[status(source)].icon" size="xs" />
                {{ statuses[status(source)].text }}
              </q-item-label>
            </template>
            <template #action="{ source }">
              <q-btn
                flat
                round
                color="secondary"
                :icon="symRoundedEdit"
                :aria-label="`Change the name of ${source.title}`"
                @click="rename(source)"
              />
              <q-btn
                flat
                round
                color="secondary"
                :icon="symRoundedDelete"
                :aria-label="`Delete ${source.title}`"
                @click="confirmDelete(source)"
              />
            </template>
          </source-list>
        </load-state>
      </div>
    </page-content>

    <q-footer v-if="library.data && subject">
      <div
        class="q-pa-md gap-md"
        :class="$q.screen.gt.xs ? 'row items-center' : 'column'"
      >
        <template v-if="open">
          <div class="col">
            <q-icon :name="symRoundedLock" size="xs" />
            This subject has an open draft. Approve or reject it before you read
            a different document.
          </div>
          <q-btn
            color="primary"
            label="Open the ingestion"
            :to="{
              name: 'ingestion',
              params: { subjectId: subject.id, ingestionId: open.id }
            }"
          />
        </template>
        <template v-else>
          <div class="col text-secondary break-word" aria-live="polite">
            {{
              selectedSource
                ? `Selected: “${selectedSource.title}”`
                : "Select one document. The app reads one document at a time."
            }}
          </div>
          <q-btn
            color="primary"
            :icon="symRoundedPlayArrow"
            label="Read this document"
            :disable="!selectedSource"
            :loading="starting"
            @click="start"
          />
        </template>
      </div>
    </q-footer>
  </q-page>
</template>

<script setup lang="ts">
import {
  symRoundedCheck,
  symRoundedClose,
  symRoundedDelete,
  symRoundedDescription,
  symRoundedEdit,
  symRoundedLock,
  symRoundedPlayArrow
} from "@quasar/extras/material-symbols-rounded";
import { useQuasar } from "quasar";
import { computed, ref } from "vue";
import { useRouter } from "vue-router";

import { api, ApiError, notifyError, type Schemas } from "@/api/client";
import AppHeader from "@/components/AppHeader.vue";
import IngestionStatus from "@/components/IngestionStatus.vue";
import LoadState from "@/components/LoadState.vue";
import PageContent, { pageStyle } from "@/components/PageContent.vue";
import SourceList from "@/components/SourceList.vue";
import SourceUploader from "@/components/SourceUploader.vue";
import { isOpen, sourceStatus, type SourceStatus } from "@/ingestion";
import { useLibraryStore } from "@/stores/library";

type Source = Schemas["SourceSummary"];

const { subjectId = undefined } = defineProps<{
  subjectId?: number | undefined;
}>();

const statuses: Record<SourceStatus, { icon: string; text: string }> = {
  open: { icon: symRoundedPlayArrow, text: "The app reads it now" },
  included: { icon: symRoundedCheck, text: "In this subject" },
  rejected: { icon: symRoundedClose, text: "Draft rejected" },
  absent: { icon: symRoundedDescription, text: "Not in this subject" }
};

const $q = useQuasar();
const router = useRouter();
const library = useLibraryStore();
void library.load();

const subject = computed(() =>
  library.subjects.find(({ id }) => id === subjectId)
);
const open = computed(() =>
  library.ingestions.find(
    ingestion => ingestion.subject_id === subjectId && isOpen(ingestion)
  )
);
const sources = computed(() => {
  const isRead = ({ id }: Source) => Number(id === open.value?.source_id);
  return library.sources.toSorted(
    (a, b) => isRead(b) - isRead(a) || b.id - a.id
  );
});
const status = (source: Source) =>
  sourceStatus(source, subjectId!, library.ingestions);
const subjectTitles = ({ subject_ids }: Source) =>
  library.subjects
    .filter(({ id }) => subject_ids.includes(id))
    .map(({ title }) => title)
    .join(", ");

const selected = ref<number>();
const isSelectable = (source: Source) =>
  !!subject.value &&
  !open.value &&
  ["absent", "rejected"].includes(status(source));
const selectedSource = computed(() =>
  library.sources.find(
    source => source.id === selected.value && isSelectable(source)
  )
);

const starting = ref(false);
async function start() {
  starting.value = true;
  try {
    const { id } = await api("post", "/api/ingestions", {
      body: { subject_id: subjectId!, source_id: selectedSource.value!.id }
    });
    await router.push({
      name: "ingestion",
      params: { subjectId, ingestionId: id }
    });
  } catch (error) {
    notifyError(error);
    void library.load();
  } finally {
    starting.value = false;
  }
}

function rename({ id, title }: Source) {
  $q.dialog({
    title: "Change the name of the document",
    color: "primary",
    prompt: {
      model: title,
      outlined: true,
      label: "Name",
      maxlength: 200,
      isValid: value => !!value.trim()
    },
    ok: { label: "Save", color: "primary" },
    cancel: { label: "Cancel", outline: true, color: "primary" }
  }).onOk(async (value: string) => {
    try {
      await api("patch", "/api/sources/{source_id}", {
        path: { source_id: id },
        body: { title: value }
      });
    } catch (error) {
      notifyError(error);
    }
    void library.load();
  });
}

function explain(title: string, message: string) {
  $q.dialog({ title, message, ok: { label: "Close", color: "primary" } });
}

function confirmDelete({ id, title }: Source) {
  if (
    library.ingestions.some(
      ingestion => ingestion.source_id === id && isOpen(ingestion)
    )
  ) {
    explain(
      "You cannot delete this document now",
      `The app makes a draft from “${title}”. Approve or reject the draft first.`
    );
    return;
  }
  $q.dialog({
    title: "Delete this document?",
    message: `The app deletes “${title}” and its pages from the library of all subjects.`,
    ok: { label: "Delete the document", color: "primary" },
    cancel: { label: "Cancel", outline: true, color: "primary" }
  }).onOk(async () => {
    try {
      await api("delete", "/api/sources/{source_id}", {
        path: { source_id: id }
      });
      if (selected.value === id) selected.value = undefined;
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        explain(
          "You cannot delete this document",
          `Some concepts or exercises refer to “${title}”. It must stay, because you must be able to see their source.`
        );
      } else {
        notifyError(error);
      }
    }
    void library.load();
  });
}
</script>
