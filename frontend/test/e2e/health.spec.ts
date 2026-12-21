import { expect, test } from "@playwright/test";

test("the page shows the healthy status", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("status")).toHaveText(
    "The system operates correctly."
  );
});
