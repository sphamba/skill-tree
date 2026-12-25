<template>
  <div
    ref="root"
    class="fit relative-position overflow-hidden area"
    :class="{ 'area--disabled': disable }"
    :style="gridStyle(view, size)"
    @pointerdown="press"
    @pointermove="move"
    @pointerup="end"
    @pointercancel="end"
    @contextmenu.prevent
    v-on="zoomable ? { wheel: scroll } : {}"
  >
    <q-resize-observer :debounce="0" @resize="resize" />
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
</template>

<script setup lang="ts">
import { computed, ref, shallowRef, useTemplateRef, watch } from "vue";

import {
  canvasBox,
  fullView,
  gridStyle,
  moveCanvas,
  padView,
  type Point,
  type Stroke
} from "@/drawing";
import { movePointer, type Size, type View } from "@/zoom";

import DrawingLines from "./DrawingLines.vue";

/** The lines and the pointers of a drawing. The parent sets the size. */
const { disable, zoomable = false } = defineProps<{
  disable: boolean;
  /** Two fingers, the right button and the wheel move an area without edges. */
  zoomable?: boolean;
}>();
const strokes = defineModel<Stroke[]>({ required: true });

const root = useTemplateRef("root");
const size = ref<Size>({ width: 1, height: 1 });
const view = ref<View>({ scale: 1, x: 0, y: 0 });
const viewBox = computed(() => canvasBox(view.value, size.value));

function showAll() {
  view.value = (zoomable ? fullView : padView)(strokes.value, size.value);
}
defineExpose({ showAll });

let isShown = false;
/** After the first view, the center of a zoomable area stays in the center. */
function resize(area: Size) {
  // A closed dialog has no size.
  if (!area.width) return;
  size.value = area;
  if (!zoomable || !isShown) showAll();
  isShown = true;
}

watch(strokes, value => {
  if (!zoomable && !value.length) showAll();
});

const line = shallowRef<Stroke>([]);
/** The pointer that draws. */
let pointer: { id: number; type: string } | undefined;
let penUsed = false;
/** The touches of a zoomable area, or the mouse with its right button. */
const pointers = new Map<number, Point>();
let isMoving = false;

function press(event: PointerEvent) {
  const { button, pointerId: id, pointerType: type } = event;
  if (button !== 0 && !(zoomable && button === 2)) return;
  if (pointer && pointer.type !== "touch") return;
  const isTouch = type === "touch";
  // With a pen, a touch is the palm of the hand. It can come before the pen.
  if (type === "pen") {
    penUsed = true;
    pointers.clear();
    discard();
  }
  if (zoomable && (isTouch || button)) {
    if (pointers.size === 2) return;
    pointers.set(id, pointOf(event));
    isMoving = !!button || pointers.size === 2;
    if (isMoving) discard();
  }
  root.value!.setPointerCapture(id);
  if (button || isMoving || pointer || disable || (penUsed && isTouch)) return;
  pointer = { id, type };
  line.value = [position(event)];
}

function move(event: PointerEvent) {
  const { pointerId: id } = event;
  if (pointers.has(id)) {
    const change = movePointer(pointers, id, pointOf(event));
    if (isMoving) view.value = moveCanvas(view.value, change);
  }
  if (id !== pointer?.id) return;
  const point = position(event);
  const last = line.value.at(-1)!;
  const distance = Math.hypot(point.x - last.x, point.y - last.y);
  if (distance * view.value.scale >= 1.5) line.value = [...line.value, point];
}

function end({ pointerId: id }: PointerEvent) {
  if (pointers.delete(id)) isMoving = false;
  if (id !== pointer?.id) return;
  strokes.value = [...strokes.value, line.value];
  discard();
}

function discard() {
  line.value = [];
  pointer = undefined;
}

function scroll(event: WheelEvent) {
  event.preventDefault();
  const unit = event.deltaMode ? 30 : 1;
  const [x, y] = [event.deltaX * unit, event.deltaY * unit];
  const from = pointOf(event);
  view.value = moveCanvas(
    view.value,
    event.ctrlKey
      ? // One step of a mouse wheel is much larger than one of a trackpad.
        { factor: Math.exp(-0.01 * Math.max(-25, Math.min(25, y))), from }
      : { from, to: { x: from.x - x, y: from.y - y } }
  );
}

/** The distance from the center of the area. */
function pointOf({ clientX, clientY }: MouseEvent): Point {
  const { left, top } = root.value!.getBoundingClientRect();
  return {
    x: clientX - left - size.value.width / 2,
    y: clientY - top - size.value.height / 2
  };
}

function position(event: PointerEvent): Point {
  const { x, y } = pointOf(event);
  const { scale, x: left, y: top } = view.value;
  return { x: (x - left) / scale, y: (y - top) / scale };
}
</script>

<style scoped lang="scss">
.area {
  background:
    linear-gradient(var(--raised) 1.5px, transparent 0),
    linear-gradient(90deg, var(--raised) 1.5px, transparent 0), var(--surface);
  cursor: crosshair;
  touch-action: none;
  user-select: none;

  &--disabled {
    cursor: default;
  }
}
</style>
