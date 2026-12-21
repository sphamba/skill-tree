import { defineConfig } from "oxlint";

export default defineConfig({
  ignorePatterns: ["src/api/schema.d.ts"],
  plugins: ["eslint", "import", "promise", "typescript", "unicorn", "vue"],
  categories: { correctness: "error" }
});
