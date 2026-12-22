<template>
  <div>
    <div
      ref="pad"
      class="pad relative-position overflow-hidden"
      :class="{ 'pad--disabled': disable }"
      @pointerdown="start"
      @pointermove="move"
      @pointerup="end"
      @pointercancel="end"
      @contextmenu.prevent
    >
      <q-resize-observer :debounce="0" @resize="fit" />
      <drawing-lines
        class="absolute-full fit"
        :strokes
        :view-box
        aria-label="Your drawing"
      />
      <drawing-lines
        class="absolute-full fit"
        :strokes="[line]"
        :view-box
        aria-hidden="true"
      />
      <div
        v-if="!strokes.length && !line.length"
        class="absolute-center full-width text-center text-secondary no-pointer-events"
      >
        Draw your answer here
      </div>
    </div>
    <div class="row justify-end">
      <q-btn
        flat
        :disable="disable || !strokes.length"
        :icon="symRoundedUndo"
        label="Undo"
        @click="strokes = strokes.slice(0, -1)"
      />
      <q-btn
        flat
        :disable="disable || !strokes.length"
        :icon="symRoundedDelete"
        label="Clear"
        @click="strokes = []"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import {
  symRoundedDelete,
  symRoundedUndo
} from "@quasar/extras/material-symbols-rounded";
import { computed, onMounted, ref, shallowRef, useTemplateRef } from "vue";

import { drawingBox, type Point, type Stroke } from "@/drawing";

import DrawingLines from "./DrawingLines.vue";

/** An area to draw with a mouse, a finger or a pen. */
const { disable = false } = defineProps<{ disable?: boolean }>();
const strokes = defineModel<Stroke[]>({ required: true });

const pad = useTemplateRef("pad");
// A touch on the area draws and does not scroll, so all of it must be in view.
onMounted(() => pad.value!.scrollIntoView({ block: "nearest" }));

const size = ref({ width: 1, height: 1 });
const scale = ref(1);
const viewBox = computed(
  () =>
    `0 0 ${size.value.width / scale.value} ${size.value.height / scale.value}`
);

/** Makes the lines smaller if they are outside of a smaller area. */
function fit({ width, height }: { width: number; height: number }) {
  size.value = { width, height };
  const box = drawingBox(strokes.value);
  scale.value = strokes.value.length
    ? Math.min(1, width / (box.x + box.width), height / (box.y + box.height))
    : 1;
}

const line = shallowRef<Stroke>([]);
let pointer: { id: number; type: string } | undefined;
let penUsed = false;

function start(event: PointerEvent) {
  if (disable || event.button !== 0) return;
  const isPen = event.pointerType === "pen";
  penUsed ||= isPen;
  // With a pen, a touch is the palm of the hand. It can come before the pen.
  if (penUsed && event.pointerType === "touch") return;
  if (pointer && !(isPen && pointer.type === "touch")) return;
  pointer = { id: event.pointerId, type: event.pointerType };
  pad.value!.setPointerCapture(event.pointerId);
  line.value = [position(event)];
}

function move(event: PointerEvent) {
  if (event.pointerId !== pointer?.id) return;
  const events = event.getCoalescedEvents();
  const points = [...line.value];
  for (const point of (events.length ? events : [event]).map(position)) {
    const last = points.at(-1)!;
    if (Math.hypot(point.x - last.x, point.y - last.y) >= 1.5) {
      points.push(point);
    }
  }
  line.value = points;
}

function end(event: PointerEvent) {
  if (event.pointerId !== pointer?.id) return;
  strokes.value = [...strokes.value, line.value];
  line.value = [];
  pointer = undefined;
}

function position({ clientX, clientY }: PointerEvent): Point {
  const { left, top } = pad.value!.getBoundingClientRect();
  const { clientLeft, clientTop } = pad.value!;
  return {
    x: (clientX - left - clientLeft) / scale.value,
    y: (clientY - top - clientTop) / scale.value
  };
}
</script>

<style scoped lang="scss">
.pad {
  height: clamp(220px, 38svh, 420px);
  background:
    linear-gradient(var(--raised) 1.5px, transparent 0) 0 0 / 24px 24px,
    linear-gradient(90deg, var(--raised) 1.5px, transparent 0) 0 0 / 24px 24px,
    var(--surface);
  border: 2px solid var(--outline);
  border-radius: 14px;
  cursor: crosshair;
  scroll-margin: 90px 0 220px;
  touch-action: none;
  user-select: none;

  &--disabled {
    cursor: default;
  }
}
</style>
