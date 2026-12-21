import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { Quasar } from "quasar";
import { expect, test, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import App from "@/App.vue";
import routes from "@/router/routes";

const ok = () => Response.json({ status: "ok", database: "ok" });

async function mountPage() {
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push("/");
  return mount(App, { global: { plugins: [Quasar, createPinia(), router] } });
}

test("shows the progress and then the healthy status", async () => {
  const { promise, resolve } = Promise.withResolvers<Response>();
  vi.stubGlobal("fetch", () => promise);
  const page = await mountPage();
  const status = page.get("[role=status]");
  expect(status.text()).toBe("The system check is in progress.");

  resolve(ok());
  await flushPromises();
  expect(status.text()).toBe("The system operates correctly.");
  expect(page.find("button").exists()).toBe(false);
});

test.each([
  [
    "The database is not available.",
    () =>
      Response.json(
        { status: "error", database: "unavailable" },
        { status: 503 }
      )
  ],
  ["The backend is not reachable.", () => new Response("", { status: 500 })]
])("shows '%s' and tries again", async (message, failure) => {
  const fetchMock = vi.fn(async () => failure());
  vi.stubGlobal("fetch", fetchMock);
  const page = await mountPage();
  await flushPromises();
  expect(page.get("[role=status]").text()).toBe(message);

  fetchMock.mockImplementation(async () => ok());
  await page.get("button").trigger("click");
  await flushPromises();
  expect(page.get("[role=status]").text()).toBe(
    "The system operates correctly."
  );
});
