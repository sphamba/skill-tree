import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { Dialog, Notify, Quasar } from "quasar";
import { expect, test, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import App from "@/App.vue";
import routes from "@/router/routes";

async function mountApp(path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push(path);
  const app = mount(App, {
    global: {
      plugins: [
        [Quasar, { plugins: { Dialog, Notify } }],
        createPinia(),
        router
      ]
    }
  });
  await flushPromises();
  return app;
}

test("explains an error, then loads the data again", async () => {
  vi.stubGlobal("fetch", async () => new Response("", { status: 500 }));
  const app = await mountApp("/");
  expect(app.get("[role=alert]").text()).toContain("error 500");

  vi.stubGlobal("fetch", async (path: string) =>
    Response.json(
      path.endsWith("/tree")
        ? { themes: [], concepts: [], to_strengthen: [] }
        : []
    )
  );
  await app.get("[role=alert] button").trigger("click");
  await flushPromises();
  expect(app.text()).toContain("You have no subjects yet");
});

test.each([
  ["/nothing", "This page does not exist."],
  ["/subjects/1/tree/2", "Skill tree"],
  ["/subjects/1/concepts/2/lesson/3", "Lesson"],
  ["/subjects/1/concepts/2/exercises", "Exercises"],
  ["/subjects/1/ingestions/2", "Ingestion"]
])("%s shows its page", async (path, text) => {
  expect((await mountApp(path)).text()).toContain(text);
});
