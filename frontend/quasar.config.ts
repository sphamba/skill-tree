import { defineConfig } from "#q-app";
import { allowedHosts, appHost, backendPort, frontendPort } from "./env";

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
    host: appHost,
    allowedHosts,
    port: frontendPort,
    strictPort: true,
    open: false,
    proxy: {
      // The backend compares the Host header with the origin of a change.
      "/api": {
        target: `http://127.0.0.1:${backendPort}`,
        changeOrigin: false
      }
    }
  }
}));
