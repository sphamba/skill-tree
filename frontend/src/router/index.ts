import { defineRouter } from "#q-app";
import { createRouter, createWebHistory } from "vue-router";

import routes from "./routes";

export default defineRouter(() =>
  createRouter({
    history: createWebHistory(import.meta.env.QUASAR_VUE_ROUTER_BASE),
    routes,
    scrollBehavior: (to, from, savedPosition) =>
      savedPosition ?? (to.name === from.name ? undefined : { top: 0 })
  })
);
