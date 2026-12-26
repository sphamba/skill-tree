<template>
  <div ref="scroller" class="scroller" @pointerdown="startDrag">
    <div
      ref="map"
      class="map"
      :style="{ width: `${layout.width}px`, height: `${layout.height}px` }"
    >
      <svg :width="layout.width" :height="layout.height" aria-hidden="true">
        <mask
          v-for="{ mask, path, reversed } in lines.filter(({ mask }) => mask)"
          :id="mask"
          :key="mask"
          maskUnits="userSpaceOnUse"
          x="0"
          y="0"
          :width="layout.width"
          :height="layout.height"
        >
          <path
            class="wave"
            pathLength="1"
            :d="path"
            :style="{ '--from': reversed ? -1 : 1 }"
          />
        </mask>
        <path
          v-for="{ key, path, color, classes, mask } in lines"
          :key
          :d="path"
          :class="classes"
          :style="color"
          :mask="mask && `url(#${mask})`"
        />
      </svg>

      <section
        v-for="(theme, index) in themes"
        :key="theme.id"
        :style="theme.color"
        :aria-label="theme.title"
      >
        <div
          class="absolute theme-title"
          :style="{
            translate: `${layout.themes[index]!.x + THEME_GAP}px calc(${layout.themes[index]!.y}px - 50%)`,
            width: `${titles.themes[index]!.width}px`
          }"
        >
          <h2 class="text-theme break-word">{{ theme.title }}</h2>
          <div v-if="theme.note" class="text-theme text-weight-bold">
            {{ theme.note }}
          </div>
        </div>
        <ul>
          <li
            v-for="node in nodesOf(theme.id)"
            :key="node.concept.id"
            class="absolute"
            :style="{ translate: `${node.x}px ${node.y}px` }"
          >
            <button
              type="button"
              class="absolute row no-wrap items-center concept pressable"
              :class="[
                lookClasses(node.concept),
                {
                  'concept--current': node.concept.id === current,
                  'concept--next': isShownNext(node.concept)
                }
              ]"
              :style="{
                left: `${-node.radius}px`,
                gap: `${TITLE_GAP}px`,
                transformOrigin: `${node.radius}px 0`
              }"
              :data-concept="node.concept.id"
              :aria-label="describe(node.concept)"
              :aria-current="node.concept.id === current ? 'true' : undefined"
              @click="emit('select', node.concept.id)"
            >
              <span class="relative-position">
                <app-icon
                  :item="node.concept"
                  :size="`${node.radius * 2}px`"
                  class="block circle"
                />
                <app-icon
                  v-if="change?.part && node.concept.id === change.completed"
                  :item="node.concept"
                  :size="`${node.radius * 2}px`"
                  class="absolute-top-left circle circle--fill"
                />
                <transition name="q-transition--scale">
                  <span
                    v-if="STATUS[look(node.concept).status].badge"
                    class="absolute flex flex-center badge"
                  >
                    <q-icon :name="STATUS[look(node.concept).status].icon" />
                  </span>
                </transition>
                <span
                  v-if="node.concept.failed"
                  class="absolute flex flex-center badge badge--failed"
                >
                  <q-icon :name="FAILED.icon" />
                </span>
                <span
                  v-if="node.concept.strengthen"
                  class="absolute flex flex-center badge badge--strengthen"
                >
                  <q-icon :name="STRENGTHEN.icon" />
                </span>
                <transition name="q-transition--fade">
                  <span v-if="shownCount(node.concept)" class="absolute count">
                    {{ shownCount(node.concept) }}
                  </span>
                </transition>
              </span>
              <span
                class="break-word title"
                :style="{ width: `${node.title.width}px` }"
              >
                {{ node.concept.title }}
              </span>
            </button>
            <button
              v-for="port in node.ports"
              :key="port.concept.id"
              type="button"
              class="absolute row no-wrap items-center port pressable"
              :class="lookClasses(port.concept)"
              :style="{
                ...colors.get(port.concept.theme),
                left: `${node.radius + TITLE_GAP - 6}px`,
                top: `${port.y - PORT_HEIGHT / 2}px`,
                height: `${PORT_HEIGHT}px`,
                width: `${PORT_WIDTH + 6}px`
              }"
              :aria-label="`${port.concept.title}. ${port.label} in another theme. ${STATUS[port.concept.status].label}. Go to this concept.`"
              @click="emit('jump', port.concept.id)"
            >
              <app-icon :item="port.concept" size="28px" class="circle" />
              <span class="ellipsis-2-lines break-word">
                {{ port.concept.title }}
              </span>
            </button>
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useQuasar } from "quasar";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  useTemplateRef,
  watch
} from "vue";

import type { ThemeColor } from "@/colors";
import { isReduced, longMove } from "@/motion";
import {
  conceptBox,
  exerciseCount,
  FAILED,
  isFilled,
  isReached,
  measureText,
  neighborsOutside,
  PORT_HEIGHT,
  PORT_WIDTH,
  STATUS,
  STRENGTHEN,
  TITLE_GAP,
  type Key,
  type Neighbors,
  type TreeChange,
  type TreeConcept,
  type TreeTheme
} from "@/tree";
import { layoutTree } from "@/tree-layout";

import AppIcon from "./AppIcon.vue";

const {
  themes,
  concepts,
  colors,
  current = undefined,
  selected = undefined,
  next = undefined,
  change = undefined
} = defineProps<{
  /** The themes on the map. Links to other themes show as small circles. */
  themes: (TreeTheme & { color: ThemeColor })[];
  concepts: TreeConcept[];
  colors: Map<Key, ThemeColor>;
  /** The concept with a ring. */
  current?: Key | undefined;
  /** The concept with highlighted lines. */
  selected?: Key | undefined;
  /** The concept to learn next. */
  next?: Key | undefined;
  /** The change that the map shows now. */
  change?: TreeChange | undefined;
}>();
const emit = defineEmits<{ select: [id: Key]; jump: [id: Key] }>();

const THEME_GAP = 16;
const NO_NEIGHBORS: Neighbors = { needs: [], opens: [] };

const $q = useQuasar();
const sizes = computed(() => {
  const { width } = $q.screen;
  return $q.screen.gt.sm
    ? {
        maxWidth: Math.min(640, Math.max(400, width / themes.length - 60)),
        trunk: 130,
        radius: 28,
        hubRadius: 38,
        concept: { widths: [116, 170], character: 8.2, line: 19 },
        theme: { widths: [150, 250], character: 13.2, line: 29 }
      }
    : {
        maxWidth: width - 16,
        trunk: 60,
        radius: 24,
        hubRadius: 32,
        concept: { widths: [108, 150], character: 7.8, line: 18 },
        theme: { widths: [150, 230], character: 12.1, line: 27 }
      };
});

const titles = computed(() => ({
  themes: themes.map(({ title }) => measureText(title, sizes.value.theme)),
  concepts: new Map(
    concepts.map(({ id, title }) => [
      id,
      measureText(title, sizes.value.concept)
    ])
  )
}));

/** The concepts that open two or more concepts of their theme have a larger circle. */
const radii = computed(() => {
  const themeOf = new Map(concepts.map(({ id, theme }) => [id, theme]));
  const children = new Map<Key, number>();
  for (const { theme, requires } of concepts) {
    for (const id of requires) {
      if (themeOf.get(id) === theme) {
        children.set(id, (children.get(id) ?? 0) + 1);
      }
    }
  }
  const { radius, hubRadius } = sizes.value;
  return new Map(
    concepts.map(({ id }) => [
      id,
      (children.get(id) ?? 0) > 1 ? hubRadius : radius
    ])
  );
});

const neighbors = computed(() =>
  themes.length === colors.size
    ? new Map<Key, never>()
    : new Map(themes.flatMap(({ id }) => [...neighborsOutside(concepts, id)]))
);

const layout = computed(() =>
  layoutTree(
    themes.map(({ id, note }, index) => {
      const { width, height } = titles.value.themes[index]!;
      const half = (height + (note ? 24 : 0)) / 2;
      return {
        box: { left: 10, right: THEME_GAP + width, up: half, down: half },
        concepts: concepts
          .filter(({ theme }) => theme === id)
          .map(concept => {
            const radius = radii.value.get(concept.id)!;
            return {
              id: concept.id,
              radius,
              requires: concept.requires,
              box: conceptBox(
                radius,
                titles.value.concepts.get(concept.id)!,
                neighbors.value.get(concept.id)
              )
            };
          })
      };
    }),
    sizes.value
  )
);

const nodes = computed(() =>
  concepts
    .filter(({ id }) => layout.value.concepts.has(id))
    .map(concept => {
      const radius = radii.value.get(concept.id)!;
      const title = titles.value.concepts.get(concept.id)!;
      const { needs, opens } = neighbors.value.get(concept.id) ?? NO_NEIGHBORS;
      const { up, down } = conceptBox(radius, title, { needs, opens });
      const ports = [
        ...needs.map((port, index) => ({
          concept: port,
          source: port,
          reversed: true,
          label: "Prerequisite",
          y: (index + 0.5) * PORT_HEIGHT - up
        })),
        ...opens.map((port, index) => ({
          concept: port,
          source: concept,
          reversed: false,
          label: "Opens",
          y: down - (opens.length - index - 0.5) * PORT_HEIGHT
        }))
      ];
      const position = layout.value.concepts.get(concept.id)!;
      return { concept, radius, title, ports, ...position };
    })
    .sort((a, b) => a.y - b.y || a.x - b.x)
);
const nodesOf = (theme: Key) =>
  nodes.value.filter(({ concept }) => concept.theme === theme);

const byId = computed(() => new Map(concepts.map(item => [item.id, item])));
const old = computed(
  () =>
    new Map((change?.before.concepts ?? concepts).map(item => [item.id, item]))
);

/** A concept keeps its old look until its part of the change. */
const look = (concept: TreeConcept) =>
  change && change.part < (concept.id === change.completed ? 2 : 3)
    ? (old.value.get(concept.id) ?? concept)
    : concept;
function lookClasses(concept: TreeConcept) {
  const { status } = look(concept);
  const isChanged =
    look(concept) === concept && old.value.get(concept.id)?.status !== status;
  const isCompleted = concept.id === change?.completed;
  return [
    `concept--${status}`,
    {
      "concept--filled": isFilled(status),
      "concept--done": isChanged && isCompleted,
      "concept--unlocked": isChanged && !isCompleted
    }
  ];
}
const shownCount = (concept: TreeConcept) =>
  exerciseCount(
    change?.part && concept.id === change.completed ? concept : look(concept)
  );
const isShownNext = (concept: TreeConcept) =>
  change?.part === 0
    ? concept.id === change.before.next
    : concept.id === next && look(concept).status === concept.status;

const lines = computed(() => {
  type States = Map<Key, TreeConcept>;
  const trunk = themes.map(({ id, color }, index) => ({
    key: `trunk ${id}`,
    path: layout.value.themes[index]!.path,
    color,
    kind: "parent",
    source: undefined as Key | undefined,
    reversed: false,
    isReached: (states: States) =>
      [...states.values()].some(
        concept => concept.theme === id && isReached(concept)
      ),
    outside: false,
    hot: false
  }));
  const links = layout.value.lines.map(line => {
    const { from, to, kind, path, reversed } = line;
    const target = byId.value.get(to)!;
    const source = from === undefined ? target : byId.value.get(from)!;
    return {
      key: `${from} ${to}`,
      path,
      color: colors.get(source.theme)!,
      kind,
      source: from,
      reversed,
      isReached: (states: States) =>
        kind === "parent"
          ? isReached(states.get(to)!)
          : isFilled(states.get(from!)!.status),
      outside: target.status === "outside",
      hot:
        selected !== undefined &&
        from !== undefined &&
        (from === selected || to === selected)
    };
  });
  const ports = nodes.value.flatMap(({ concept, radius, x, y, ports: own }) =>
    own.map(port => {
      const side = Math.sign(port.y);
      const start = x + radius * 0.5;
      return {
        key: `port ${concept.id} ${port.concept.id}`,
        path: `M${start} ${y + side * radius * 0.87}Q${start} ${y + port.y} ${x + radius + TITLE_GAP} ${y + port.y}`,
        color: colors.get(port.source.theme)!,
        kind: "prerequisite",
        source: port.source.id,
        reversed: port.reversed,
        isReached: (states: States) =>
          isFilled(states.get(port.source.id)!.status),
        outside: false,
        hot: false
      };
    })
  );
  const order = (line: (typeof trunk)[number]) =>
    Number(line.kind === "parent") + 2 * Number(line.isReached(byId.value));
  const all = [...trunk, ...links].sort((a, b) => order(a) - order(b));
  return [
    ...all.map(line => ({ ...line, hot: false })),
    // The copies are on top, and the other lines keep their place in the document.
    ...all
      .filter(({ hot }) => hot)
      .map(line => ({ ...line, key: `${line.key} hot` })),
    ...ports
  ].flatMap(({ key, path, reversed, color, kind, outside, hot, ...line }) => {
    const reached = line.isReached(byId.value);
    const isChanged = reached !== line.isReached(old.value);
    const isWave =
      isChanged &&
      line.source !== undefined &&
      line.source === change!.completed;
    const shown = {
      key,
      path,
      reversed,
      color,
      mask: isWave ? `wave ${key}`.replaceAll(" ", "-") : undefined,
      classes: [
        `line-${kind}`,
        {
          "line--reached": reached,
          "line--outside": outside,
          "line--hot": hot
        }
      ]
    };
    const edge = {
      ...shown,
      key: `${key} edge`,
      mask: shown.mask && `${shown.mask}-edge`,
      classes: ["line-edge"]
    };
    const all = hot && reached && kind === "parent" ? [edge, shown] : [shown];
    if (!isChanged) return all;
    // The new line covers the old one, which stays below it until the end of the change.
    const before = {
      ...shown,
      key: `${key} old`,
      mask: undefined,
      classes: [
        `line-${kind}`,
        "line--old",
        { "line--outside": outside, "line--hot": hot }
      ]
    };
    return change!.part < (isWave ? 2 : 3) ? [before] : [before, ...all];
  });
});

function describe(concept: TreeConcept) {
  const { title, status, exercises, passed = 0, failed, requires } = concept;
  const needed = requires.flatMap(id => byId.value.get(id)?.title ?? []);
  return [
    title,
    concept.id === next && "Next concept",
    STATUS[status].label,
    concept.strengthen && STRENGTHEN.label,
    failed && FAILED.label,
    exercises && `${passed} of ${exercises} exercises passed`,
    needed.length && `Needs ${needed.join(", ")}`
  ]
    .filter(Boolean)
    .join(". ");
}

const scroller = useTemplateRef("scroller");
const map = useTemplateRef("map");
/** The scroller moves the map to the sides, and the content of the page moves it up and down. */
const page = () => scroller.value!.closest(".page-content")!;

/** Scrolls to a concept if it is on the map, and gives it the focus if necessary. */
function show(
  id: Key,
  { focus = false, onlyIfHidden = false, smooth = false } = {}
) {
  const position = layout.value.concepts.get(id);
  if (!position) return false;
  const { left, top } = map.value!.getBoundingClientRect();
  const view = scroller.value!.getBoundingClientRect();
  const pageView = page().getBoundingClientRect();
  const x = left + position.x - view.left;
  const y = top + position.y - pageView.top;
  const isVisible =
    x > 60 && x < view.width - 160 && y > 80 && y < pageView.height - 80;
  if (!onlyIfHidden || !isVisible) {
    const behavior = smooth ? "smooth" : "instant";
    scroller.value!.scrollBy({ left: x - view.width / 2, behavior });
    page().scrollBy({ top: y - pageView.height / 2, behavior });
  }
  if (focus) {
    map
      .value!.querySelector<HTMLElement>(
        `[data-concept="${CSS.escape(`${id}`)}"]`
      )
      ?.focus({ preventScroll: true });
  }
  return true;
}
defineExpose({ show, showTop: () => page().scrollTo(0, 0) });

/** Keeps the concept in the middle of the screen at its place when the tree changes. */
watch(layout, async ({ concepts: positions }, { concepts: old }) => {
  const before = map.value!.getBoundingClientRect();
  const distance = ({ x, y }: { x: number; y: number }) =>
    Math.hypot(
      before.left + x - window.innerWidth / 2,
      before.top + y - window.innerHeight / 2
    );
  const [anchor] = [...old.keys()]
    .filter(id => positions.has(id))
    .sort((a, b) => distance(old.get(a)!) - distance(old.get(b)!));
  if (anchor === undefined) return;
  const [from, to] = [old.get(anchor)!, positions.get(anchor)!];
  await nextTick();
  const moved = map.value!.getBoundingClientRect();
  const x = moved.left + to.x - before.left - from.x;
  const y = moved.top + to.y - before.top - from.y;
  // Each call stops a smooth scroll.
  if (x) scroller.value!.scrollLeft += x;
  if (y && page().scrollTop) page().scrollBy({ top: y, behavior: "instant" });
  const after = map.value!.getBoundingClientRect();
  if (isReduced()) return;
  // The concepts start their transition at the old positions of the old map.
  slideFrom(before.left - after.left, before.top - after.top);
});

function slideFrom(x: number, y: number) {
  map.value!.animate(
    [{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }],
    longMove()
  );
}

/** Slides the tree to its new place if a panel opens or closes next to it. */
let size: { view: number; window: number } | undefined;
const observer = new ResizeObserver(([entry]) => {
  const old = size;
  size = { view: entry!.contentRect.width, window: window.innerWidth };
  if (!old || old.window !== size.window || isReduced()) return;
  const space = (view: number) => Math.max(0, view - layout.value.width) / 2;
  const distance = space(old.view) - space(size.view);
  if (distance) slideFrom(distance, 0);
});
onMounted(() => observer.observe(scroller.value!));
onBeforeUnmount(() => observer.disconnect());

/** Moves the tree with the mouse. Touch screens have their own scroll. */
function startDrag(down: PointerEvent) {
  if (down.pointerType !== "mouse" || down.button) return;
  let { clientX: x, clientY: y } = down;
  let dragged = false;
  const move = (event: PointerEvent) => {
    const distance = Math.hypot(
      event.clientX - down.clientX,
      event.clientY - down.clientY
    );
    if (!dragged && distance < 5) return;
    dragged = true;
    scroller.value?.classList.add("scroller--dragged");
    scroller.value?.scrollBy({ left: x - event.clientX, behavior: "instant" });
    page().scrollBy({ top: y - event.clientY, behavior: "instant" });
    ({ clientX: x, clientY: y } = event);
  };
  const stop = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", stop);
    window.removeEventListener("pointercancel", stop);
    scroller.value?.classList.remove("scroller--dragged");
    if (!dragged) return;
    // The click of the drag comes directly after this event.
    const cancel = (event: MouseEvent) => event.stopPropagation();
    window.addEventListener("click", cancel, { capture: true, once: true });
    setTimeout(() => window.removeEventListener("click", cancel, true));
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", stop);
  window.addEventListener("pointercancel", stop);
}
</script>

<style scoped lang="scss">
.scroller {
  overflow: auto hidden;
  cursor: grab;
  user-select: none;

  &--dragged {
    cursor: grabbing;

    * {
      pointer-events: none;
    }
  }
}

.map {
  --node: var(--surface);
  position: relative;
  box-sizing: content-box;
  margin: 0 auto;
  border: solid transparent;
  border-width: 0 24px 32px;

  @media (max-width: $breakpoint-sm-max) {
    border-width: 0 8px 32px;
  }

  .body--dark & {
    --node: #0e101b;
  }
}

svg {
  display: block;
  overflow: visible;
}

ul {
  margin: 0;
  padding: 0;
  list-style: none;
}

li,
.theme-title {
  top: 0;
  left: 0;
}

path {
  fill: none;
  stroke-linecap: round;
}

@media (prefers-reduced-motion: no-preference) {
  li,
  .theme-title,
  path {
    transition:
      translate var(--move-time) var(--spring-soft),
      d var(--move-time) var(--spring-soft),
      stroke var(--grow-time),
      stroke-width var(--grow-time) var(--spring),
      opacity var(--move-time);
  }

  .skill-tree--live li,
  .skill-tree--live .theme-title,
  .skill-tree--live path {
    @starting-style {
      opacity: 0;
    }
  }

  .circle {
    transition:
      color var(--grow-time),
      background-color var(--grow-time),
      box-shadow var(--grow-time);
  }

  .circle :deep(.drawing *) {
    transition:
      fill var(--grow-time),
      stroke var(--grow-time);
  }

  /* A line that changes has its own animation. */
  .line--old,
  [mask] {
    transition: none;
  }

  .wave {
    transition: none;
    animation: wave var(--wave-time) ease-in-out;
  }

  .circle--fill {
    animation: fill var(--grow-time) ease-in-out;
  }

  .concept--done > :first-child {
    animation: bounce var(--move-time);
  }

  .concept--unlocked > :first-child {
    animation: jump 0.4s;
  }
}

/* The new size must be there immediately, because the scroll position needs it. */
@media (prefers-reduced-motion: reduce) {
  .map,
  .map * {
    transition: none !important;
  }
}

/* It uncovers a line from its source, so that the dots of the line do not move. */
.wave {
  stroke: #fff;
  stroke-width: 20px;
  stroke-linecap: butt;
  stroke-dasharray: 1 2;
}

@keyframes wave {
  from {
    stroke-dashoffset: var(--from);
  }
}

.circle--fill {
  clip-path: circle(50%);
}

@keyframes fill {
  from {
    clip-path: circle(0);
  }
}

@keyframes bounce {
  40% {
    transform: scale(1.12);
  }

  75% {
    transform: scale(0.97);
  }
}

.line-parent {
  stroke: var(--outline);
  stroke-width: 2.6px;

  &.line--hot {
    stroke: var(--q-primary);
    stroke-width: 4px;
  }

  &.line--outside {
    stroke-dasharray: 6 6;
    stroke-linecap: butt;
  }

  &.line--reached {
    stroke: var(--theme);
    stroke-width: 10px;
  }
}

.line-edge {
  stroke: var(--q-primary);
  stroke-width: 17px;
}

.line-prerequisite {
  stroke: var(--outline);
  stroke-width: 2px;
  /* The dots have the same centers as the larger dots. */
  stroke-dasharray: 1 10;
  stroke-dashoffset: -0.5px;

  &.line--reached,
  &.line--hot {
    stroke: var(--theme);
    stroke-width: 4px;
    stroke-dasharray: 2 9;
    stroke-dashoffset: 0;
  }
}

.theme-title {
  h2 {
    font-size: 23px;
    font-weight: 400;
    line-height: 29px;

    @media (max-width: $breakpoint-sm-max) {
      font-size: 21px;
      line-height: 27px;
    }
  }

  div {
    font-family: var(--display-font);
    font-size: 18px;
    line-height: 24px;
  }
}

button {
  padding: 0;
  color: inherit;
  font: inherit;
  text-align: left;
  background: none;
  border: 0;
  border-radius: 28px;
  cursor: pointer;
}

.concept {
  min-height: 48px;
  font-size: 15px;
  font-weight: 600;
  line-height: 19px;
  transform: translateY(-50%);

  @media (max-width: $breakpoint-sm-max) {
    font-size: 14px;
    line-height: 18px;
  }
}

.port {
  gap: 6px;
  font-size: 12.5px;
  line-height: 15px;
}

.circle {
  box-sizing: border-box;
  flex: none;
  color: var(--theme);
  background: var(--node);
  box-shadow: inset 0 0 0 3px var(--theme);
}

.concept--new .circle {
  background: color-mix(in srgb, var(--theme) 18%, var(--node));
}

.concept--locked,
.concept--outside {
  color: var(--q-secondary);
  font-weight: 500;

  .circle {
    color: var(--q-secondary);
    box-shadow: inset 0 0 0 3px var(--outline);
  }

  .circle :deep(.drawing) {
    --drawing-text: var(--q-secondary);
    --drawing-theme: var(--q-secondary);
    --drawing-accent: var(--q-secondary);
    --drawing-background: var(--node);
  }
}

.concept--outside .circle {
  border: 3px dashed var(--outline);
  box-shadow: none;
}

.concept--filled .circle,
.concept .circle--fill {
  color: var(--on-theme);
  background: var(--theme);
  box-shadow: inset 0 0 0 3px var(--theme);

  :deep(.drawing) {
    --drawing-text: var(--on-theme);
    --drawing-line: var(--on-theme);
    --drawing-theme: var(--on-theme);
    --drawing-accent: var(--on-theme);
    --drawing-background: var(--theme);
  }
}

.concept--next .circle {
  animation: pulse 1.6s ease-in-out infinite alternate;
}

@keyframes pulse {
  from {
    outline: 5px solid color-mix(in srgb, var(--theme) 45%, transparent);
  }

  to {
    outline: 11px solid color-mix(in srgb, var(--theme) 25%, transparent);
  }
}

.concept--current .circle {
  outline: 4px solid var(--q-primary);
  outline-offset: 4px;
  animation: none;
}

.badge {
  bottom: -3px;
  left: -5px;
  width: 23px;
  height: 23px;
  color: var(--page);
  font-size: 15px;
  background: var(--q-secondary);
  border: 2px solid var(--page);
  border-radius: 50%;

  &--failed {
    top: -3px;
    bottom: auto;
    background: var(--q-negative);
  }

  &--strengthen {
    background: var(--q-primary);
  }
}

.count {
  bottom: -9px;
  left: 50%;
  padding: 0 7px;
  color: var(--theme);
  font-size: 13px;
  font-weight: 700;
  line-height: 17px;
  background: var(--node);
  border: 2.5px solid var(--theme);
  border-radius: 11px;
  transform: translateX(-50%);
}

.concept--locked .count {
  color: var(--q-secondary);
  border-color: var(--outline);
}
</style>
