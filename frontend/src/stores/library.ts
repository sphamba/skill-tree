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

  /**
   * The tree of each subject as the learner saw it last, or as it was before the first
   * exercises. A page can show it immediately.
   */
  const trees = new Map<number, Schemas["SubjectTree"]>();
  /**
   * For each subject, the concepts with a passed exercise since the learner saw the tree,
   * in this order. The last one that is completed is the last completion.
   */
  const practiced = new Map<number, number[]>();

  return {
    data,
    error,
    load,
    subjects,
    sources,
    ingestions,
    addSource,
    trees,
    practiced
  };
});
