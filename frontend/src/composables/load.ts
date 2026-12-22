import { ref, shallowRef } from "vue";

import { errorMessage } from "@/api/client";

/** Keeps the result of the latest call of `request`. The old data stays during a new call. */
export function useLoad<T>(request: () => Promise<T>) {
  const data = shallowRef<T>();
  const error = ref<string>();
  let latest = 0;

  async function load() {
    const call = ++latest;
    try {
      const result = await request();
      if (call !== latest) return;
      data.value = result;
      error.value = undefined;
    } catch (reason) {
      if (call === latest) error.value = errorMessage(reason);
    }
  }

  return { data, error, load };
}
