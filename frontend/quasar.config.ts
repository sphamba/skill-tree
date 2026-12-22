import { defineConfig } from "#q-app";
import { backendPort, frontendPort } from "./ports";

export default defineConfig(() => ({
  css: ["app.scss"],

  framework: {
    config: {
      dark: "auto",
      notify: { position: "top", color: "primary" }
    },
    iconSet: "svg-material-symbols-rounded",
    plugins: ["AppVisibility", "Dialog", "Loading", "Notify"]
  },

  build: {
    vueRouterMode: "history",
    typescript: {
      strict: true,
      vueShim: true
    },

    extendViteConf(viteConf) {
      // Quasar selects a free port before Vite starts, which defeats strictPort.
      viteConf.server = { ...viteConf.server, port: frontendPort };
      // The Content-Security-Policy refuses fonts in data URLs.
      viteConf.build = { ...viteConf.build, assetsInlineLimit: 0 };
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
