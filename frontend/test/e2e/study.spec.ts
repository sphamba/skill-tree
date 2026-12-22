import { expect, test } from "@playwright/test";

import { mockApi } from "./mock-api";

const subject = (id: number, title: string, concepts: [number, number][]) => ({
  id,
  title,
  description: "",
  language: "English",
  icon_path: null,
  source_ids: [1],
  themes: concepts.map(([all, completed], index) => ({
    id: index + 1,
    title: `Theme ${index + 1}`,
    concepts: all,
    concepts_completed: completed
  }))
});

const concept = (id: number, completed: boolean, parent_ids: number[]) => ({
  id,
  theme_id: 1,
  title: `Concept ${id}`,
  description: "",
  icon_path: null,
  from_sources: true,
  completed,
  parent_ids,
  prerequisite_ids: []
});

const source = {
  id: 1,
  title: "Lecture notes",
  kind: "document",
  media_type: "application/pdf",
  pages: 24,
  subject_ids: [1, 2]
};

const ingestion = {
  id: 5,
  subject_id: 1,
  source_id: 1,
  step: "reading",
  error: null
};

const answers = {
  "GET /api/subjects": [
    subject(1, "Statistics", []),
    subject(2, "Linear algebra", [[4, 1]]),
    subject(3, "Mechanics", [[2, 2]])
  ],
  "GET /api/sources": [source],
  "GET /api/ingestions": [ingestion],
  "GET /api/ingestions/5": { ...ingestion, pages: 24, pages_done: 8 },
  "GET /api/subjects/2/tree": {
    themes: [{ id: 1, title: "Theme 1" }],
    concepts: [concept(1, true, []), concept(2, false, [1])]
  }
};

test("the learner finds a subject and continues with the next concept", async ({
  page
}) => {
  await mockApi(page, answers);
  await page.goto("/");
  const rows = page.getByRole("region", { name: "Subjects" }).getByRole("link");
  await expect(rows).toHaveText([/Linear algebra/, /Mechanics/, /Statistics/]);

  await page.getByRole("combobox", { name: "Sort by" }).click();
  await page.getByRole("option", { name: "Progress" }).click();
  await expect(rows.first()).toContainText("Mechanics");

  await page.getByRole("searchbox").fill("ALGÉBRA");
  await expect(rows).toHaveCount(1);
  await rows.first().click();
  await expect(page).toHaveURL("/subjects/2");
  await page.getByRole("link", { name: "Continue: Concept 2" }).click();
  await expect(page).toHaveURL("/subjects/2/concepts/2/lesson");
  await page.goBack();
  await expect(page).toHaveURL("/subjects/2");
});

test("the status of an ingestion follows the server and opens its page", async ({
  page
}) => {
  await mockApi(page, answers);
  await page.goto("/subjects/1");
  await expect(page.getByText("Reading page 9 of 24")).toBeVisible();

  const review = { ...ingestion, step: "review" };
  await mockApi(page, {
    ...answers,
    "GET /api/ingestions": [review],
    "GET /api/ingestions/5": { ...review, pages: 24, pages_done: 24 }
  });
  await page.getByText("A draft is ready for review").click();
  await expect(page).toHaveURL("/subjects/1/ingestions/5");
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 360, height: 740 } });

  test("a tap opens and closes the details below the row", async ({ page }) => {
    await mockApi(page, answers);
    await page.goto("/subjects");
    const row = page.getByRole("link", { name: /Linear algebra/ });
    await expect(row).toHaveAttribute("aria-expanded", "false");
    await row.click();
    await expect(page.getByText("1 of 4 concepts completed")).toBeVisible();
    await expect(row).toHaveAttribute("aria-expanded", "true");
    await row.click();
    await expect(page).toHaveURL("/subjects");
    await expect(page.getByText("1 of 4 concepts completed")).toBeHidden();
  });
});

test("the appearance stays after a reload", async ({ page }) => {
  await mockApi(page, answers);
  await page.goto("/");
  await page.getByRole("button", { name: "Menu" }).click();
  await page.getByRole("menuitemradio", { name: "Dark" }).click();
  await expect(page.locator("body")).toHaveClass(/body--dark/);
  await page.reload();
  await expect(page.locator("body")).toHaveClass(/body--dark/);
});

test("the page shows the data of the backend", async ({ page }) => {
  await page.goto("/");
  await expect(
    page
      .getByRole("region", { name: "Subjects" })
      .or(page.getByText("You have no subjects yet"))
  ).toBeVisible();
});
