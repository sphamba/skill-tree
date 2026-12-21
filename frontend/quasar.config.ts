import { defineConfig } from "#q-app";
import { backendPort, frontendPort } from "./ports";

export default defineConfig(() => ({
  build: {
    typescript: {
      strict: true,
      vueShim: true
    },

    // Quasar selects a free port before Vite starts, which defeats strictPort.
    extendViteConf(viteConf) {
      viteConf.server = { ...viteConf.server, port: frontendPort };
    }
  },

  devServer: {
    host: "127.0.0.1",
    port: frontendPort,
    strictPort: true,
    open: false,
    proxy: {
      "/api": `http://127.0.0.1:${backendPort}`
    }
  }
}));
