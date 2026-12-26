import { nextTick, onBeforeUnmount, ref } from "vue";

/**
 * The height that the on-screen keyboard hides at the bottom of the page. It is 0 in
 * browsers that make the page smaller. A focused text field stays in view.
 */
export function useKeyboardHeight() {
  const height = ref(0);
  const viewport = window.visualViewport;

  async function update() {
    if (!viewport || viewport.scale > 1) return;
    height.value = Math.max(
      0,
      Math.round(
        document.documentElement.clientHeight -
          viewport.height -
          viewport.offsetTop
      )
    );
    // The page is lower after the update.
    await nextTick();
    if (document.activeElement?.matches("textarea, input")) {
      document.activeElement.scrollIntoView({ block: "nearest" });
    }
  }

  viewport?.addEventListener("resize", update);
  onBeforeUnmount(() => viewport?.removeEventListener("resize", update));
  return height;
}
