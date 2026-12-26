<template>
  <div
    ref="content"
    class="page-content scroll"
    tabindex="-1"
    @scrollend="save"
  >
    <slot />
  </div>
</template>

<script lang="ts">
/** The `style-fn` of a `q-page` with this content: the space between the header and footer. */
export const pageStyle = (offset: number) => ({
  "--content-height": `calc(100dvh - ${offset}px)`
});
</script>

<script setup lang="ts">
import { nextTick, onMounted, useTemplateRef, watch } from "vue";
import { useRoute } from "vue-router";

/**
 * The content of a page with a fixed footer. It scrolls, and the document does not. The
 * browser history keeps its scroll position, as the router does for the document.
 */
const content = useTemplateRef("content");
const route = useRoute();

function save() {
  const contentScroll = content.value?.scrollTop;
  window.history.replaceState({ ...window.history.state, contentScroll }, "");
}

function scrollTo(top: number) {
  content.value?.scrollTo({ top });
}

/** Goes to the saved position, or to the top if the learner did not see the page before. */
function restore() {
  scrollTo(window.history.state?.contentScroll ?? 0);
}
defineExpose({ scrollTo, restore });

/** Runs after the content selects its own position, for example the next concept. */
async function open() {
  await nextTick();
  if (window.history.state?.contentScroll === undefined) save();
  else restore();
}
let position = window.history.state?.position;
watch(
  () => route.fullPath,
  () => {
    const { state } = window.history;
    // The router copies the state to a page that replaces another one.
    if (state?.position === position) {
      window.history.replaceState({ ...state, contentScroll: undefined }, "");
    }
    position = state?.position;
    void open();
  }
);
onMounted(async () => {
  await open();
  // The keys scroll the content only if the focus is in it.
  if (document.activeElement === document.body) {
    content.value?.focus({ preventScroll: true });
  }
});
</script>
