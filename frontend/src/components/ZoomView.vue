<template>
  <div
    ref="root"
    class="relative-position zoom-view"
    :class="{ 'zoom-view--corner': corner }"
  >
    <slot />
    <button
      type="button"
      class="absolute-full open"
      :class="{ 'open--corner': corner }"
      :aria-label="`Open larger: ${label}`"
      aria-haspopup="dialog"
      @click="show"
    >
      <span class="row flex-center hint">
        <q-icon :name="symRoundedZoomIn" size="20px" />
      </span>
    </button>

    <dialog
      ref="dialog"
      class="fixed-full layer"
      :class="{ 'layer--closing': closing }"
      :aria-label="label"
      @cancel.prevent="close"
      @close="close"
      @keydown.stop="moveWithKey"
      @keyup.stop
    >
      <template v-if="view">
        <div
          class="absolute-top overflow-hidden stage"
          :style="{ height: `${screen.height}px` }"
          @pointerdown="press"
          @pointermove="move"
          @pointerup="pointers.delete($event.pointerId)"
          @pointercancel="pointers.delete($event.pointerId)"
          @wheel.prevent="zoomWithWheel"
          @click="tap"
        >
          <div
            ref="large"
            class="absolute no-pointer-events picture"
            :style="{
              width: `${picture.width}px`,
              height: `${picture.height}px`,
              left: `${(screen.width - picture.width) / 2}px`,
              top: `${(screen.height - picture.height) / 2}px`,
              transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})`
            }"
          >
            <slot />
          </div>
        </div>
        <div
          class="absolute-bottom row flex-center gap-md controls"
          :style="{ height: `${CONTROLS}px` }"
          @click.self="close"
        >
          <q-btn
            round
            outline
            :icon="symRoundedRemove"
            aria-label="Zoom out"
            @click="zoom(1 / STEP)"
          />
          <q-btn
            round
            outline
            :icon="symRoundedAdd"
            aria-label="Zoom in"
            @click="zoom(STEP)"
          />
          <q-btn
            round
            outline
            autofocus
            :icon="symRoundedClose"
            aria-label="Close"
            @click="close"
          />
        </div>
      </template>
    </dialog>
  </div>
</template>

<script setup lang="ts">
import {
  symRoundedAdd,
  symRoundedClose,
  symRoundedRemove,
  symRoundedZoomIn
} from "@quasar/extras/material-symbols-rounded";
import { useQuasar } from "quasar";
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";

import { morph } from "@/motion";
import type { Point } from "@/tree-layout";
import {
  fitScale,
  measurePointers,
  moveView,
  type Size,
  type View
} from "@/zoom";

/**
 * A picture that opens in a layer above the page, where the user can zoom and move it.
 * The layer is a `<dialog>` in this place of the page, so that it keeps the theme color.
 */
const { label, corner = false } = defineProps<{
  /** The description of the picture. */
  label: string;
  /** Only the corner opens the picture, because its text can be selected or scrolled. */
  corner?: boolean;
}>();

/** The height of the buttons below the picture. */
const CONTROLS = 78;
const STEP = 1.5;
const MOVE = 60;
const CENTER: Point = { x: 0, y: 0 };

const $q = useQuasar();
/** The part of the screen for the picture. */
const screen = computed<Size>(() => ({
  width: $q.screen.width,
  height: $q.screen.height - CONTROLS
}));

const root = useTemplateRef("root");
const dialog = useTemplateRef("dialog");
const large = useTemplateRef("large");
/** The size of the picture in the page. */
const picture = ref<Size>({ width: 1, height: 1 });
/** Undefined while the layer is closed. */
const view = ref<View>();

const showAll = () => {
  view.value = { ...CENTER, scale: fitScale(picture.value, screen.value) };
};
watch(screen, () => view.value && showAll());

async function show() {
  closing.value = false;
  const element = root.value!.firstElementChild!;
  const { width, height } = element.getBoundingClientRect();
  const equations = [...element.querySelectorAll(".katex-display")];
  picture.value = {
    width: Math.max(width, ...equations.map(({ scrollWidth }) => scrollWidth)),
    height
  };
  pointers.clear();
  showAll();
  await nextTick();
  dialog.value!.showModal();
  void morph(large.value!, element.getBoundingClientRect());
}

/** The layer closes immediately. Only its picture stays until it is back in its place. */
const closing = ref(false);
async function close() {
  if (closing.value || !view.value) return;
  closing.value = true;
  await nextTick();
  dialog.value!.close();
  await morph(
    large.value!,
    root.value!.firstElementChild!.getBoundingClientRect(),
    { closes: true }
  );
  if (closing.value) view.value = undefined;
  closing.value = false;
}

function change(options: Parameters<typeof moveView>[3]) {
  view.value = moveView(view.value!, picture.value, screen.value, options);
}
const zoom = (factor: number, from = CENTER) => change({ factor, from });

const pointOf = ({ clientX, clientY }: MouseEvent): Point => ({
  x: clientX - screen.value.width / 2,
  y: clientY - screen.value.height / 2
});

const pointers = new Map<number, Point>();
let start: Point = CENTER;
let isMoved = false;

function press(event: PointerEvent) {
  if (event.button || pointers.size === 2) return;
  if (!pointers.size) {
    start = pointOf(event);
    isMoved = false;
  } else {
    isMoved = true;
  }
  pointers.set(event.pointerId, pointOf(event));
  (event.currentTarget as Element).setPointerCapture(event.pointerId);
}

function move(event: PointerEvent) {
  if (!pointers.has(event.pointerId)) return;
  const point = pointOf(event);
  isMoved ||= Math.hypot(point.x - start.x, point.y - start.y) > 8;
  if (!isMoved) return;
  const before = measurePointers([...pointers.values()] as [Point, Point?]);
  pointers.set(event.pointerId, point);
  const after = measurePointers([...pointers.values()] as [Point, Point?]);
  change({
    factor: before.distance ? after.distance / before.distance : 1,
    from: before.center,
    to: after.center
  });
}

function zoomWithWheel(event: WheelEvent) {
  const pixels = event.deltaY * (event.deltaMode ? 30 : 1);
  zoom(Math.exp(-pixels * (event.ctrlKey ? 0.01 : 0.002)), pointOf(event));
}

let lastTap = 0;
/** A tap outside closes the layer. Two taps zoom in, or show all of the picture again. */
function tap(event: MouseEvent) {
  if (isMoved) return;
  const { scale, x, y } = view.value!;
  const { width, height } = picture.value;
  const point = pointOf(event);
  if (
    Math.abs(point.x - x) > (width * scale) / 2 ||
    Math.abs(point.y - y) > (height * scale) / 2
  ) {
    void close();
    return;
  }
  const isDouble = event.timeStamp - lastTap < 350;
  lastTap = isDouble ? 0 : event.timeStamp;
  if (!isDouble) return;
  if (scale > fitScale(picture.value, screen.value) * 1.01) showAll();
  else zoom(3, point);
}

function moveWithKey(event: KeyboardEvent) {
  if (event.ctrlKey || event.metaKey || event.altKey || !view.value) return;
  const factor = { "+": STEP, "=": STEP, "-": 1 / STEP }[event.key];
  const to = {
    ArrowLeft: { x: MOVE, y: 0 },
    ArrowRight: { x: -MOVE, y: 0 },
    ArrowUp: { x: 0, y: MOVE },
    ArrowDown: { x: 0, y: -MOVE }
  }[event.key];
  if (!factor && !to) return;
  event.preventDefault();
  if (factor) zoom(factor);
  else change({ from: CENTER, to: to! });
}
</script>

<style scoped lang="scss">
.zoom-view--corner {
  min-height: 44px;
  padding-right: 44px;
}

.open {
  padding: 0;
  color: inherit;
  background: none;
  border: 0;
  cursor: zoom-in;

  &--corner {
    top: auto;
    left: auto;
    width: 44px;
    height: 44px;
  }
}

.hint {
  position: absolute;
  right: 4px;
  bottom: 4px;
  width: 32px;
  height: 32px;
  background: var(--surface);
  border: 1px solid var(--outline);
  border-radius: 50%;
}

.layer {
  width: 100%;
  max-width: none;
  height: 100%;
  max-height: none;
  padding: 0;
  color: inherit;
  background: rgb(0 0 0 / 80%);
  border: 0;
  animation: darken var(--move-time);

  &::backdrop {
    background: none;
  }

  /* The browser keeps the closed layer on top of the page. */
  &--closing {
    z-index: $z-fullscreen;
    display: block;
    background: none;
    pointer-events: none;
    transition:
      background var(--leave-time),
      overlay var(--leave-time) allow-discrete;

    .controls {
      visibility: hidden;
    }
  }
}

@keyframes darken {
  from {
    background: transparent;
  }
}

.controls {
  animation: rise var(--move-time) var(--spring);
}

.stage {
  cursor: grab;
  touch-action: none;
  user-select: none;

  &:active {
    cursor: grabbing;
  }
}

.picture {
  background: var(--surface);
}
</style>
