<template>
  <q-dialog
    v-model="open"
    :position="$q.screen.gt.sm ? 'right' : 'standard'"
    :maximized="!$q.screen.gt.sm"
    full-height
    :aria-label="reference.source_title"
    @keydown.left="goTo(page - 1)"
    @keydown.right="goTo(page + 1)"
    @before-show="show(reference.page_number)"
  >
    <q-card class="column no-wrap" style="width: 640px">
      <q-card-section class="row no-wrap items-start q-pb-sm">
        <div class="col">
          <h2 class="text-h6 break-word">{{ reference.source_title }}</h2>
          <div class="text-secondary" aria-live="polite">
            Page {{ page }}<template v-if="pages"> of {{ pages }}</template>
          </div>
        </div>
        <q-btn
          v-close-popup
          flat
          round
          :icon="symRoundedClose"
          aria-label="Close"
        />
      </q-card-section>

      <div class="col scroll source-viewer__pages q-pa-md">
        <load-state :ready="!!details" :error @retry="load">
          <zoom-view
            v-if="!error"
            :label="`Page ${page} of ${reference.source_title}`"
          >
            <div class="relative-position">
              <img
                :key="`page ${page}`"
                :src="`/api/sources/${reference.source_id}/pages/${page}/image`"
                :alt="`Page ${page} of ${reference.source_title}`"
                class="block full-width"
                @load="showBoxes('auto')"
                @error="showImageError"
              />
              <div
                v-for="(box, index) in boxes"
                :key="index"
                ref="boxElements"
                class="absolute source-viewer__box"
                :style="{
                  left: `${box.left * 100}%`,
                  top: `${box.top * 100}%`,
                  width: `${(box.right - box.left) * 100}%`,
                  height: `${(box.bottom - box.top) * 100}%`
                }"
              />
            </div>
          </zoom-view>
        </load-state>
      </div>

      <q-card-actions
        v-if="pages > 1 || hasHighlights"
        align="center"
        class="gap-md q-pa-md"
      >
        <div v-if="pages > 1" class="full-width row items-center gap-md">
          <q-btn
            flat
            round
            :disable="page <= 1"
            :icon="symRoundedChevronLeft"
            aria-label="Previous page"
            @click="goTo(page - 1)"
          />
          <div
            class="q-px-md"
            :class="$q.screen.gt.xs ? 'col' : 'col-12 order-first'"
          >
            <q-slider
              v-model="position"
              :min="1"
              :max="pages"
              thumb-size="30px"
              track-size="10px"
              :label-value="`Page ${position} of ${pages}`"
              aria-label="Page"
              @change="goTo"
            />
          </div>
          <q-input
            :model-value="typed ?? position"
            outlined
            dense
            inputmode="numeric"
            input-class="text-right"
            :suffix="`of ${pages}`"
            aria-label="Page number"
            class="source-viewer__number"
            :class="{ 'q-mx-auto': !$q.screen.gt.xs }"
            @update:model-value="typed = String($event ?? '')"
            @keydown.left.stop
            @keydown.right.stop
            @keydown.enter="goToTyped"
            @blur="goToTyped"
          />
          <q-btn
            flat
            round
            :disable="page >= pages"
            :icon="symRoundedChevronRight"
            aria-label="Next page"
            @click="goTo(page + 1)"
          />
        </div>
        <q-btn
          v-if="hasHighlights"
          outline
          label="Go to the referenced text"
          @click="goToText"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import {
  symRoundedChevronLeft,
  symRoundedChevronRight,
  symRoundedClose
} from "@quasar/extras/material-symbols-rounded";
import { computed, ref, useTemplateRef, watch } from "vue";

import { api } from "@/api/client";
import { useLoad } from "@/composables/load";
import { passageBoxes, type PageReference } from "@/references";

import LoadState from "./LoadState.vue";
import ZoomView from "./ZoomView.vue";

/**
 * Shows the page images of a source. If the reference has boxes or passages, its page has
 * the highlighted text.
 */
const { reference } = defineProps<{ reference: PageReference }>();
const open = defineModel<boolean>({ required: true });

const page = ref(reference.page_number);
/** The page of the slider. The user can move it before the page changes. */
const position = ref(page.value);
/** The text of the number field while the user changes it. */
const typed = ref<string>();
const boxElements = useTemplateRef<HTMLElement[]>("boxElements");
const hasHighlights = computed(
  () => reference.boxes.length > 0 || !!reference.passages?.length
);
const onReference = computed(() => page.value === reference.page_number);

const {
  data: details,
  error,
  load
} = useLoad(() =>
  api("get", "/api/sources/{source_id}/pages/{page_number}", {
    path: { source_id: reference.source_id, page_number: page.value }
  })
);
const pages = computed(() => details.value?.pages ?? 0);
const boxes = computed(() => {
  if (!onReference.value) return [];
  const { boxes: known, passages = [] } = reference;
  return details.value?.page_number === page.value
    ? [...known, ...passageBoxes(details.value, passages)]
    : known;
});
watch(
  () => reference.source_id,
  () => {
    details.value = undefined;
    error.value = undefined;
  }
);
watch([page, () => reference.source_id], load, { immediate: true });

function show(target: number) {
  page.value = position.value = target;
  typed.value = undefined;
}

/** Shows the nearest page that exists. */
function goTo(target: number) {
  if (pages.value) show(Math.min(Math.max(target, 1), pages.value));
}

function goToTyped() {
  if (typed.value === undefined) return;
  const target = Math.round(Number(typed.value.trim() || NaN));
  goTo(Number.isNaN(target) ? page.value : target);
}

/** The browser can still load the image of a page that the user left. */
function showImageError({ target }: Event) {
  if ((target as Element).isConnected) {
    error.value = "The image of the page is not available.";
  }
}

function showBoxes(behavior: ScrollBehavior) {
  boxElements.value?.[0]?.scrollIntoView({ behavior, block: "center" });
}

watch(boxes, () => showBoxes("auto"), { flush: "post" });

function goToText() {
  if (onReference.value) showBoxes("smooth");
  else show(reference.page_number);
}
</script>

<style scoped lang="scss">
.source-viewer {
  &__pages {
    background: var(--raised);
  }

  &__number {
    width: 140px;
  }

  &__box {
    background: var(--highlight);
    border-radius: 3px;
    outline: 2px solid #b98900;
    mix-blend-mode: multiply;
  }
}
</style>
