import { defineStore } from "pinia";
import { ref } from "vue";

import type { paths } from "@/api/schema";

type Health = paths["/api/health"]["get"]["responses"][
  | 200
  | 503]["content"]["application/json"];

export const useHealthStore = defineStore("health", () => {
  const state = ref<
    "loading" | "ok" | "database-unavailable" | "backend-unreachable"
  >("loading");

  async function check() {
    state.value = "loading";
    try {
      const response = await fetch("/api/health");
      const { database }: Partial<Health> = await response.json();
      state.value =
        database === "ok"
          ? "ok"
          : database === "unavailable"
            ? "database-unavailable"
            : "backend-unreachable";
    } catch {
      state.value = "backend-unreachable";
    }
  }

  return { state, check };
});
