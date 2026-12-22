import { isIP } from "node:net";

import { loadEnv } from "vite";

const env = loadEnv("", `${import.meta.dirname}/..`, [
  "ALLOWED_HOSTS",
  "APP_HOST",
  "BACKEND_PORT",
  "FRONTEND_PORT"
]);

export const backendPort = Number(env.BACKEND_PORT || 8000);
export const frontendPort = Number(env.FRONTEND_PORT || 9000);
export const appHost = env.APP_HOST || "127.0.0.1";
if (!isIP(appHost)) {
  throw new Error(`APP_HOST must be an IP address, not "${appHost}".`);
}

/** Vite compares the names with the Host header, which can have a final point. */
export const allowedHosts = (env.ALLOWED_HOSTS ?? "")
  .split(",")
  .map(name =>
    name
      .trim()
      .toLowerCase()
      .replace(/^\.+|\.?(:\d*)?$/g, "")
  )
  .filter(Boolean)
  .flatMap(name => [name, `${name}.`]);
