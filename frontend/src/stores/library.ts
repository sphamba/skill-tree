import { defineStore } from "pinia";
import { computed } from "vue";

import { api, type Schemas } from "@/api/client";
import { useLoad } from "@/composables/load";

/** The subjects, their documents and their ingestions. */
export const useLibraryStore = defineStore("library", () => {
  const { data, error, load } = useLoad(async () => {
    const [subjects, sources, ingestions] = await Promise.all([
      api("get", "/api/subjects"),
      api("get", "/api/sources"),
      api("get", "/api/ingestions")
    ]);
    return { subjects, sources, ingestions };
  });

  const subjects = computed(() => data.value?.subjects ?? []);
  const sources = computed(() => data.value?.sources ?? []);
  const ingestions = computed(() => data.value?.ingestions ?? []);

  function addSource(source: Schemas["SourceRead"]) {
    if (data.value) {
      data.value = {
        ...data.value,
        sources: [...sources.value, { ...source, pages: 0, subject_ids: [] }]
      };
    }
  }

  return { data, error, load, subjects, sources, ingestions, addSource };
});
