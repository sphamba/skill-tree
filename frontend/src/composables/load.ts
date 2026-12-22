import { ref, shallowRef } from "vue";

import { ApiError, errorMessage } from "@/api/client";

/**
 * Keeps the result of the latest call of `request`. The old data stays during a new call,
 * and after an error, unless the item does not exist now.
 */
export function useLoad<T>(request: () => Promise<T>) {
  const data = shallowRef<T>();
  const error = ref<string>();
  let latest = 0;
  let loading = false;

  async function load() {
    const call = ++latest;
    loading = true;
    try {
      const result = await request();
      if (call !== latest) return;
      data.value = result;
      error.value = undefined;
    } catch (reason) {
      if (call !== latest) return;
      error.value = errorMessage(reason);
      if (reason instanceof ApiError && reason.status === 404) {
        data.value = undefined;
      }
    } finally {
      if (call === latest) loading = false;
    }
  }

  /** For polling: a slow answer must arrive before the next call starts. */
  async function refresh() {
    if (!loading) await load();
  }

  return { data, error, load, refresh };
}
