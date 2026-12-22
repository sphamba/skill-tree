import { useInterval, useQuasar } from "quasar";
import { watch } from "vue";

/** Calls the task immediately and at an interval, while it is active and the page is visible. */
export function usePolling(
  task: () => void,
  isActive: () => boolean,
  interval = 3000
) {
  const $q = useQuasar();
  const { registerInterval, removeInterval } = useInterval();
  watch(
    () => isActive() && $q.appVisible,
    active => {
      removeInterval();
      if (!active) return;
      task();
      registerInterval(task, interval);
    },
    { immediate: true }
  );
}
