<template>
  <q-dialog
    v-model="open"
    :position="$q.screen.gt.sm ? 'right' : 'standard'"
    :maximized="!$q.screen.gt.sm"
    full-height
    :aria-label="reference.source_title"
    @keydown.left="move(-1)"
    @keydown.right="move(1)"
    transition-show="fade"
    transition-hide="fade"
    @before-show="grow"
    @before-hide="
      morph(card!.$el, origin.getBoundingClientRect(), { closes: true })
    "
  >
    <q-card ref="card" class="column no-wrap" style="width: 640px">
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
                @error="error = 'The image of the page is not available.'"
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

      <q-card-actions align="between" class="no-wrap">
        <q-btn
          flat
          round
          :disable="page <= 1"
          :icon="symRoundedChevronLeft"
          aria-label="Previous page"
          @click="move(-1)"
        />
        <q-btn
          v-if="reference.boxes.length || reference.passages?.length"
          outline
          label="Go to the referenced text"
          @click="goToText"
        />
        <q-btn
          flat
          round
          :disable="page >= pages"
          :icon="symRoundedChevronRight"
          aria-label="Next page"
          @click="move(1)"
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
import type { QCard } from "quasar";
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";

import { api } from "@/api/client";
import { useLoad } from "@/composables/load";
import { morph } from "@/motion";
import { passageBoxes, type PageReference } from "@/references";

import LoadState from "./LoadState.vue";
import ZoomView from "./ZoomView.vue";

/** Shows the page image of a source with the highlighted text of a reference. */
const { reference, origin } = defineProps<{
  reference: PageReference;
  /** The viewer grows from this element. */
  origin: HTMLElement;
}>();
const open = defineModel<boolean>({ required: true });

const page = ref(reference.page_number);
const boxElements = useTemplateRef<HTMLElement[]>("boxElements");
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
watch([page, () => reference.source_id], load, { immediate: true });

const card = useTemplateRef<QCard>("card");
async function grow() {
  page.value = reference.page_number;
  await nextTick();
  if (card.value) void morph(card.value.$el, origin.getBoundingClientRect());
}

function move(step: number) {
  const next = page.value + step;
  if (next >= 1 && next <= pages.value) page.value = next;
}

function showBoxes(behavior: ScrollBehavior) {
  boxElements.value?.[0]?.scrollIntoView({ behavior, block: "center" });
}

watch(boxes, () => showBoxes("auto"), { flush: "post" });

function goToText() {
  if (onReference.value) showBoxes("smooth");
  else page.value = reference.page_number;
}
</script>

<style scoped lang="scss">
.source-viewer {
  &__pages {
    background: var(--raised);
  }

  &__box {
    background: var(--highlight);
    border-radius: 3px;
    outline: 2px solid #b98900;
    mix-blend-mode: multiply;
  }
}
</style>
