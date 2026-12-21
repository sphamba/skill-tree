import { defineConfig } from "oxfmt";

export default defineConfig({
  ignorePatterns: ["pnpm-lock.yaml", "src/api/schema.d.ts"],
  printWidth: 80,
  arrowParens: "avoid",
  trailingComma: "none"
});
