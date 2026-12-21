import { loadEnv } from "vite";

const env = loadEnv("", `${import.meta.dirname}/..`, [
  "BACKEND_PORT",
  "FRONTEND_PORT"
]);

export const backendPort = Number(env.BACKEND_PORT || 8000);
export const frontendPort = Number(env.FRONTEND_PORT || 9000);
