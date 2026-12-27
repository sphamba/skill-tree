import { defineRouter } from "#q-app";
import { createRouter, createWebHistory } from "vue-router";

import { ApiError, notifyError } from "@/api/client";

import { slidePages } from "@/motion";

import routes from "./routes";

export default defineRouter(() => {
  const router = createRouter({
    history: createWebHistory(import.meta.env.QUASAR_VUE_ROUTER_BASE),
    routes,
    scrollBehavior: (to, from, savedPosition) =>
      savedPosition ??
      // The tree goes to a concept itself.
      (to.name === from.name || to.name === "tree" ? undefined : { top: 0 })
  });
  slidePages(router);
  router.onError((error, to) => {
    console.error(error);
    notifyError(new ApiError("The app cannot open this page. Load it again."), {
      label: "Load again",
      handler: () => window.location.assign(router.resolve(to).href)
    });
  });
  return router;
});
