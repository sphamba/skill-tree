import { getTestingConfig } from "@quasar/app-vite/testing";
import { defineConfig, mergeConfig } from "vitest/config";

const quasarConfig = await getTestingConfig();
delete quasarConfig.server;

export default mergeConfig(
  quasarConfig,
  defineConfig({
    test: {
      environment: "happy-dom",
      include: ["test/unit/**/*.test.ts"]
    }
  })
);
