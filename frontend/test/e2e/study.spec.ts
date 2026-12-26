import { expect, test } from "@playwright/test";

import { mockApi } from "./mock-api";

const subject = (id: number, title: string, concepts: [number, number][]) => ({
  id,
  title,
  description: "",
  language: "English",
  icon: null,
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
  icon: null,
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
  error: null,
  pages: 24,
  pages_done: 8,
  pages_failed: 0,
  concepts: 0,
  concepts_ready: 0,
  concepts_failed: 0
};

const answers = {
  "GET /api/subjects": [
    subject(1, "Statistics", []),
    subject(2, "Linear algebra", [[4, 1]]),
    subject(3, "Mechanics", [[2, 2]])
  ],
  "GET /api/sources": [source],
  "GET /api/ingestions": [ingestion],
  "GET /api/subjects/2/tree": {
    themes: [{ id: 1, title: "Theme 1" }],
    to_strengthen: [],
    concepts: [concept(1, true, []), concept(2, false, [1])]
  }
};

test("the learner finds a subject and continues with the next concept", async ({
  page
}) => {
  await mockApi(page, answers);
  await page.goto("/");
  await expect(page).toHaveTitle("Skill tree");
  await expect(
    page.getByRole("heading", { level: 1, name: "Skill tree" })
  ).toBeVisible();
  const rows = page.getByRole("region", { name: "Subjects" }).getByRole("link");
  await expect(rows).toHaveText([/Linear algebra/, /Mechanics/, /Statistics/]);

  await page.getByRole("combobox", { name: "Sort by" }).click();
  await page.getByRole("option", { name: "Progress" }).click();
  await expect(rows.first()).toContainText("Mechanics");

  await page.getByRole("searchbox").fill("ALGÉBRA");
  await expect(rows).toHaveCount(1);
  await rows.first().click();
  await expect(page).toHaveURL("/subjects/2");
  await page.getByRole("link", { name: "Continue: Concept 2" }).hover();
  await expect(page.getByText("to strengthen")).toBeHidden();
  await page.getByRole("link", { name: "Continue: Concept 2" }).click();
  await expect(page).toHaveURL("/subjects/2/tree/2");
  await expect(page.getByRole("region", { name: "Concept 2" })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL("/subjects/2");
});

test("the learner strengthens the most urgent concept", async ({ page }) => {
  const concepts = [concept(1, true, []), concept(2, true, [1])];
  const themes = [{ id: 1, title: "Theme 1" }];
  await mockApi(page, {
    ...answers,
    "GET /api/subjects/2/tree": {
      themes,
      concepts: [...concepts, concept(3, false, [1])],
      to_strengthen: [2, 1]
    },
    "GET /api/subjects/3/tree": { themes, concepts, to_strengthen: [1] }
  });
  await page.goto("/subjects/2");
  await expect(
    page.getByRole("link", { name: "Continue: Concept 3" })
  ).toHaveClass(/bg-primary/);
  await expect(page.getByText("2 concepts to strengthen")).toBeVisible();
  const strengthen = page.getByRole("link", { name: "Strengthen: Concept" });
  await expect(strengthen).toHaveText(/Concept 2/);
  await expect(strengthen).toHaveAttribute(
    "href",
    "/subjects/2/concepts/2/strengthen"
  );
  await expect(strengthen).not.toHaveClass(/bg-primary/);

  await page.goto("/subjects/3");
  await expect(page.getByText("1 concept to strengthen")).toBeVisible();
  await expect(strengthen).toHaveClass(/bg-primary/);
});

test("long theme names leave no gap below the themes", async ({ page }) => {
  const [first] = subject(2, "Linear algebra", [[4, 1]]).themes;
  await mockApi(page, {
    ...answers,
    "GET /api/subjects": [
      {
        ...subject(2, "Linear algebra", []),
        themes: [{ ...first, title: "Vectors and linear transformations" }]
      }
    ]
  });
  await page.goto("/subjects/2");
  const themes = page.locator("section", {
    has: page.getByRole("heading", { name: /^Themes:/ })
  });
  await expect(themes).toBeVisible();
  const gap = await themes.evaluate(
    section =>
      section.getBoundingClientRect().bottom -
      section.lastElementChild!.getBoundingClientRect().bottom
  );
  expect(gap).toBeLessThan(1);
});

test("the status of an ingestion follows the server and opens its page", async ({
  page
}) => {
  await mockApi(page, answers);
  await page.goto("/subjects/1");
  await expect(page.getByText("Reading page 9 of 24")).toBeVisible();

  const review = { ...ingestion, step: "review", pages_done: 24 };
  await mockApi(page, {
    ...answers,
    "GET /api/ingestions": [review]
  });
  await page.getByText("A draft is ready for review").click();
  await expect(page).toHaveURL("/subjects/1/ingestions/5");
});

test("the steps of a new subject are in the browser history", async ({
  page
}) => {
  await mockApi(page, {
    ...answers,
    "POST /api/subjects": { id: 1 },
    "POST /api/ingestions": ingestion
  });
  await page.goto("/subjects");
  await page.getByRole("link", { name: "New subject" }).click();
  const name = page.getByLabel("Name");
  const next = page.getByRole("button", { name: "Next" });
  const heading = (text: string) => page.getByRole("heading", { name: text });
  await name.fill("Optics");
  await next.click();
  await expect(heading("Select the first document")).toBeFocused();
  await page.getByRole("radio", { name: "Lecture notes" }).click();
  await next.click();
  await expect(heading("Start to read")).toBeFocused();
  await expect(page.getByText("writes the lessons")).toBeVisible();

  await page.goBack();
  await expect(page.getByRole("radio", { checked: true })).toHaveCount(1);
  await page.goBack();
  await expect(name).toHaveValue("Optics");
  await page.goForward();
  await page.goForward();
  await expect(page.getByText("“Optics”")).toBeVisible();

  await page.getByRole("button", { name: "Start to read" }).click();
  await expect(page).toHaveURL("/subjects/1/ingestions/5");
  await page.goBack();
  await expect(page).toHaveURL("/subjects");
});

test("a new subject starts with the first step after a reload", async ({
  page
}) => {
  await mockApi(page, answers);
  await page.goto("/subjects/new?step=2");
  await page.getByLabel("Name").fill("Optics");
  await expect(page).toHaveURL("/subjects/new");
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page).toHaveURL("/subjects/new?step=2");
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page).toHaveURL("/subjects/new");
  await expect(page.getByLabel("Name")).toHaveValue("Optics");
});

test("the details of a subject can change", async ({ page }) => {
  const bodies: object[] = [];
  await mockApi(page, {
    ...answers,
    "PUT /api/subjects/2": route => {
      bodies.push(route.request().postDataJSON());
      return route.fulfill({ json: { id: 2 } });
    }
  });
  await page.goto("/subjects/2");
  await page.getByRole("button", { name: "Edit the subject" }).click();
  const dialog = page.getByRole("dialog", { name: "Edit the subject" });
  await expect(dialog.getByText("applies only to new texts")).toBeVisible();
  const name = dialog.getByLabel("Name");
  await expect(name).toHaveValue("Linear algebra");
  await name.fill(" ");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog.getByText("Write a name.")).toBeVisible();
  expect(bodies).toEqual([]);
  await name.fill("Algebra ");
  await dialog.getByLabel("Language").fill("French");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();
  expect(bodies).toEqual([
    { title: "Algebra", description: "", language: "French" }
  ]);
});

test("the deletion of a subject asks first, then goes to the list", async ({
  page
}) => {
  let subjects = answers["GET /api/subjects"];
  await mockApi(page, {
    ...answers,
    "GET /api/subjects": route => route.fulfill({ json: subjects }),
    "DELETE /api/subjects/2": route => {
      subjects = subjects.filter(({ id }) => id !== 2);
      return route.fulfill({ status: 204 });
    }
  });
  await page.goto("/subjects/2/tree");
  await page.getByRole("button", { name: "Menu" }).click();
  await page.getByRole("menuitem", { name: "Delete the subject" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Delete “Linear algebra”?");
  await expect(dialog).toContainText("The documents stay in your library.");
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await dialog.getByRole("button", { name: "Delete the subject" }).click();
  await expect(page).toHaveURL("/subjects");
  await expect(page.getByText("“Linear algebra” is deleted.")).toBeVisible();
  await expect(page.getByRole("link", { name: /Mechanics/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /Linear alg/ })).toHaveCount(0);
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 360, height: 740 } });

  test("the steps of a new subject are on one line", async ({ page }) => {
    await mockApi(page, answers);
    await page.goto("/subjects/new");
    const first = await page
      .getByText("Subject", { exact: true })
      .boundingBox();
    const last = await page.getByText("Start", { exact: true }).boundingBox();
    expect(last?.y).toBe(first?.y);
  });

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
