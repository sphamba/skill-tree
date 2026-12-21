import { createPinia, setActivePinia } from "pinia";
import { beforeEach, expect, test, vi } from "vitest";

import { useHealthStore } from "@/stores/health";

beforeEach(() => {
  setActivePinia(createPinia());
});

test.each([
  ["ok", async () => Response.json({ status: "ok", database: "ok" })],
  [
    "database-unavailable",
    async () =>
      Response.json(
        { status: "error", database: "unavailable" },
        { status: 503 }
      )
  ],
  ["backend-unreachable", async () => new Response("", { status: 500 })],
  [
    "backend-unreachable",
    async () =>
      Response.json({ detail: "Internal Server Error" }, { status: 500 })
  ],
  [
    "backend-unreachable",
    async () => {
      throw new TypeError("Failed to fetch");
    }
  ]
])("the state is %s", async (state, fetchMock) => {
  vi.stubGlobal("fetch", fetchMock);
  const health = useHealthStore();
  expect(health.state).toBe("loading");
  await health.check();
  expect(health.state).toBe(state);
});
