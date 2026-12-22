import { Dark } from "quasar";
import { ref, watchEffect } from "vue";

export type Appearance = "auto" | "light" | "dark";

const KEY = "appearance";
const stored = localStorage.getItem(KEY);

export const appearance = ref<Appearance>(
  stored === "light" || stored === "dark" ? stored : "auto"
);

/** Applies the mode of the user and remembers it. */
export function useAppearance() {
  watchEffect(() => {
    Dark.set(
      appearance.value === "auto" ? "auto" : appearance.value === "dark"
    );
    localStorage.setItem(KEY, appearance.value);
  });
}
