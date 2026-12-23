import { defineConfig, devices } from "@playwright/test";

import { backendPort, frontendPort } from "./env";

const baseURL = `http://127.0.0.1:${frontendPort}`;
const reuseExistingServer = !process.env.CI;

export default defineConfig({
  testDir: "test/e2e",
  forbidOnly: !reuseExistingServer,
  // On a slow computer, the first load of a page takes many seconds.
  expect: { timeout: 15_000 },
  use: { baseURL },
  projects: [{ name: "chromium", use: devices["Desktop Chrome"] }],
  webServer: [
    {
      name: "backend",
      command: "make -C ../backend dev",
      url: `http://127.0.0.1:${backendPort}/api/health`,
      reuseExistingServer
    },
    {
      name: "frontend",
      command: "pnpm dev",
      env: { APP_HOST: "127.0.0.1" },
      url: baseURL,
      reuseExistingServer
    }
  ]
});
