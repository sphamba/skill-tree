import { expect, test, type Page } from "@playwright/test";

import { contentScroll } from "./fixed-page";
import { mockApi } from "./mock-api";

const concept = (
  id: number,
  theme_id: number,
  title: string,
  changes: object = {}
) => ({
  id,
  theme_id,
  title,
  description: `The description of ${title}.`,
  from_sources: true,
  parent_ids: [],
  prerequisite_ids: [],
  exercises: 5,
  exercises_passed: 0,
  completed: false,
  content_state: "none",
  lesson_pages: 0,
  new_information: false,
  ...changes
});

const noLesson = {
  state: "none",
  error: null,
  new_information: false,
  id: null,
  pages: []
};

const tree = {
  themes: [
    { id: 1, title: "Vectors" },
    { id: 2, title: "Matrices" }
  ],
  concepts: [
    concept(1, 1, "Vector", { completed: true, exercises_passed: 5 }),
    concept(2, 1, "Dot product", { parent_ids: [1], exercises_passed: 2 }),
    concept(3, 1, "Cross product", {
      parent_ids: [2],
      from_sources: false,
      exercises: 0
    }),
    concept(4, 2, "Matrix", { prerequisite_ids: [2] }),
    concept(5, 2, "Determinant", { parent_ids: [4] })
  ],
  to_strengthen: [] as number[]
};

const exercise = (id: number, passed: boolean, last_attempt_at?: string) => ({
  id,
  difficulty: id,
  answer_type: "open",
  text: "Question",
  choices: [],
  passed,
  last_attempt_at
});

const answers = {
  "GET /api/subjects": [
    {
      id: 1,
      title: "Linear algebra",
      description: "",
      language: "English",
      icon_path: null,
      source_ids: [],
      themes: [
        { id: 1, title: "Vectors", concepts: 2, concepts_completed: 1 },
        { id: 2, title: "Matrices", concepts: 2, concepts_completed: 0 }
      ]
    }
  ],
  "GET /api/sources": [],
  "GET /api/ingestions": [],
  "GET /api/subjects/1/tree": tree,
  ...Object.fromEntries(
    tree.concepts.flatMap(({ id }) => [
      [`GET /api/concepts/${id}`, { ...tree.concepts[id - 1], references: [] }],
      [
        `GET /api/concepts/${id}/exercises`,
        id === 3
          ? []
          : [
              exercise(1, true, "2026-03-01T10:00:00Z"),
              exercise(2, false, "2026-03-01T10:00:00Z"),
              exercise(3, false)
            ]
      ],
      [`GET /api/concepts/${id}/lesson`, noLesson]
    ])
  )
};

const node = (page: Page, name: string) =>
  page.getByRole("button", { name: new RegExp(`^${name}\\. (?!Opens|Pre)`) });

test("the learner opens a concept and closes it with the keyboard", async ({
  page
}) => {
  await mockApi(page, answers);
  await page.goto("/subjects/1/tree");
  await expect(page.getByText("1 of 4 concepts completed")).toBeVisible();
  const next = node(page, "Dot product");
  await expect(next).toHaveAccessibleName(
    "Dot product. Next concept. Available. 2 of 5 exercises passed. Needs Vector"
  );
  await expect(next).toBeInViewport();

  await node(page, "Vector").focus();
  await page.keyboard.press("Tab");
  await expect(next).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/subjects/1/tree/2");
  const panel = page.getByRole("region", { name: "Dot product" });
  await expect(panel.getByText("The description of")).toBeVisible();
  await expect(panel.getByText("This concept has no lesson yet")).toBeVisible();
  await expect(panel.getByText("Not passed")).toBeVisible();
  const dots = panel.getByRole("img", { name: "Difficulty 2 of 5" });
  await expect(dots).toHaveCSS("width", "62px");
  await expect(dots).toHaveCSS("height", "10px");
  await expect(
    panel.getByRole("link", { name: "Do the exercises" })
  ).toHaveAttribute("href", "/subjects/1/concepts/2/exercises");

  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
  await expect(page).toHaveURL("/subjects/1/tree");
  await expect(next).toBeFocused();
});

test("each status has its own buttons", async ({ page }) => {
  await mockApi(page, answers);
  await page.goto("/subjects/1/tree/1");
  await expect(
    page.getByRole("link", { name: "Practice again" })
  ).toBeVisible();

  await node(page, "Cross product").click();
  await expect(page.getByText("but do not explain it")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Open the lesson" })
  ).toBeHidden();
  await expect(
    page.getByRole("link", { name: "Read one more document" })
  ).toHaveAttribute("href", "/subjects/1/references");

  await node(page, "Determinant").click();
  await expect(
    page.getByRole("link", { name: "Open the lesson" })
  ).toBeVisible();
  await page
    .getByText("Learn this first")
    .getByRole("link", { name: "Matrix" })
    .click();
  await expect(page).toHaveURL("/subjects/1/tree/4");
  await page.goBack();
  await expect(page).toHaveURL("/subjects/1/tree/5");
  await expect(page.getByRole("region", { name: "Determinant" })).toBeVisible();
});

test("the model writes the content of a concept without a source", async ({
  page
}) => {
  const outside = tree.concepts[2]!;
  let state = "none";
  let exercises = 0;
  await mockApi(page, {
    ...answers,
    "GET /api/subjects/1/tree": route =>
      route.fulfill({
        json: {
          ...tree,
          concepts: tree.concepts.with(2, {
            ...outside,
            exercises,
            content_state: state,
            lesson_pages: state === "ready" ? 4 : 0
          })
        }
      }),
    "GET /api/concepts/3/lesson": route =>
      route.fulfill({
        json: {
          ...noLesson,
          state,
          error: state === "failed" ? "The LLM service did not answer." : null
        }
      }),
    "POST /api/concepts/3/lesson": route => {
      state = "writing";
      return route.fulfill({ status: 202, json: { ...noLesson, state } });
    }
  });
  await page.goto("/subjects/1/tree/3");
  const panel = page.getByRole("region", { name: "Cross product" });
  await panel.getByRole("button", { name: "Write without a document" }).click();
  await expect(panel.getByRole("status")).toContainText(
    "The model writes the content."
  );
  await expect(panel.getByRole("button", { name: /Write/ })).toBeHidden();

  state = "failed";
  await expect(panel.getByText("did not answer")).toBeVisible();
  await panel.getByRole("button", { name: "Try again" }).click();
  await expect(panel.getByRole("status")).toBeVisible();

  state = "ready";
  exercises = 5;
  await expect(panel.getByText("4 short pages")).toBeVisible();
  await expect(panel.getByText("Not explained in your")).toBeVisible();
  await expect(panel.getByText("Learn this first")).toBeVisible();
  await expect(
    panel.getByRole("link", { name: "Open the lesson" })
  ).toBeVisible();
  await expect(
    panel.getByRole("link", { name: "Read one more document" })
  ).toBeVisible();
  await expect(page.getByText("1 of 5 concepts completed")).toBeVisible();
});

test("a report corrects a concept, and a failure can continue", async ({
  page
}) => {
  const reports: object[] = [];
  let changes: object = {};
  await mockApi(page, {
    ...answers,
    "GET /api/subjects/1/tree": route =>
      route.fulfill({
        json: {
          ...tree,
          concepts: tree.concepts.map(item =>
            item.id === 2 ? { ...item, ...changes } : item
          )
        }
      }),
    "POST /api/concepts/2/report": route => {
      reports.push(route.request().postDataJSON() as object);
      changes = { correcting: true };
      return route.fulfill({ status: 202, json: null });
    }
  });
  await page.goto("/subjects/1/tree/2");
  const button = (name: string) => page.getByRole("button", { name });
  const working = page.getByText("The model examines your report");
  await button("Report an error").click();
  await expect(button("Send the report")).toBeDisabled();
  await page.getByLabel("What is wrong?").fill("The title is wrong.");
  await button("Send the report").click();
  await expect(working).toBeVisible();
  await expect(button("Report an error")).toBeDisabled();

  changes = { correction_error: "The LLM did not answer." };
  await expect(page.getByRole("alert")).toContainText("did not answer");
  await button("Try again").click();
  await expect(working).toBeVisible();
  expect(reports).toEqual([{ text: "The title is wrong." }, { text: "" }]);

  changes = { title: "Scalar product" };
  await expect(
    page.getByText("The concept “Scalar product” is corrected.")
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Scalar product" })
  ).toBeVisible();
  await expect(button("Report an error")).toBeEnabled();
});

test("an open draft prevents a report about a concept", async ({ page }) => {
  await mockApi(page, {
    ...answers,
    "GET /api/ingestions": [{ id: 1, subject_id: 1, step: "review" }]
  });
  await page.goto("/subjects/1/tree/2");
  await expect(page.getByText("Approve or reject it before")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Report an error" })
  ).toBeDisabled();
});

test("the browser history shows the tree of the other subject", async ({
  page
}) => {
  await mockApi(page, {
    ...answers,
    "GET /api/subjects": [
      answers["GET /api/subjects"][0]!,
      { ...answers["GET /api/subjects"][0]!, id: 2, title: "Biology" }
    ],
    "GET /api/subjects/2/tree": {
      themes: [{ id: 5, title: "Life" }],
      concepts: [concept(51, 5, "Cell")],
      to_strengthen: []
    }
  });
  await page.goto("/subjects/1/tree");
  await expect(node(page, "Vector")).toBeVisible();
  await page.getByRole("link", { name: "Back to the subjects" }).click();
  await page.getByRole("link", { name: /Biology/ }).click();
  await page.getByRole("link", { name: "Skill tree" }).last().click();
  await expect(node(page, "Cell")).toBeVisible();
  await page.evaluate(() => history.go(-3));
  await expect(page).toHaveURL("/subjects/1/tree");
  await expect(node(page, "Vector")).toBeVisible();
  await expect(node(page, "Cell")).toBeHidden();
});

test("a concept without its content has a mark, and a poll loads only the tree", async ({
  page
}) => {
  await mockApi(page, {
    ...answers,
    "GET /api/subjects/1/tree": {
      ...tree,
      concepts: tree.concepts
        .with(0, { ...tree.concepts[0]!, content_state: "failed" })
        .with(1, { ...tree.concepts[1]!, content_state: "writing" })
    }
  });
  const requests: string[] = [];
  page.on("request", request => requests.push(new URL(request.url()).pathname));
  await page.clock.install();
  await page.goto("/subjects/1/tree/4");
  await expect(node(page, "Vector")).toHaveAccessibleName(
    "Vector. Completed. Content not complete. 5 of 5 exercises passed"
  );
  await expect(page.getByLabel("Legend")).toContainText("Content not complete");
  await expect(page.getByText("This concept has no lesson yet")).toBeVisible();
  const count = (path: string) =>
    requests.filter(request => request === path).length;
  const before = count("/api/subjects/1/tree");
  await page.clock.runFor(3000);
  await expect
    .poll(() => count("/api/subjects/1/tree"))
    .toBeGreaterThan(before);
  expect(count("/api/concepts/4/lesson")).toBe(1);
});

test("a concept to strengthen has a mark, and its panel has the button", async ({
  page
}) => {
  await mockApi(page, {
    ...answers,
    "GET /api/subjects/1/tree": { ...tree, to_strengthen: [1] }
  });
  await page.goto("/subjects/1/tree");
  await expect(node(page, "Vector")).toHaveAccessibleName(
    "Vector. Completed. To strengthen. 5 of 5 exercises passed"
  );
  await expect(page.getByLabel("Legend")).toContainText("To strengthen");
  await node(page, "Vector").click();
  const panel = page.getByRole("region", { name: "Vector" });
  await expect(panel.getByText("To strengthen")).toBeVisible();
  await expect(panel.getByRole("link", { name: "Strengthen" })).toHaveAttribute(
    "href",
    "/subjects/1/concepts/1/strengthen"
  );
});

test("a page whose code does not load has a message and an action", async ({
  page
}) => {
  await mockApi(page, answers);
  await page.goto("/subjects/1");
  const link = page.locator("a[href='/subjects/1/tree']");
  await expect(link).toBeVisible();
  await page.route(/TreePage/, route => route.abort());
  await link.click();
  await expect(page.getByRole("alert")).toContainText("cannot open this page");
  await page.unroute(/TreePage/);
  await page.getByRole("button", { name: "Load again" }).click();
  await expect(page).toHaveURL("/subjects/1/tree");
  await expect(node(page, "Vector")).toBeVisible();
});

test("the mouse moves the tree and does not open a concept", async ({
  page
}) => {
  await page.setViewportSize({ width: 1100, height: 400 });
  await mockApi(page, answers);
  await page.goto("/subjects/1/tree");
  const next = node(page, "Dot product");
  await expect(next).toBeInViewport();
  const before = await contentScroll(page);
  await next.hover();
  await page.mouse.down();
  await page.mouse.move(500, 120, { steps: 4 });
  await page.mouse.up();
  await expect(page).toHaveURL("/subjects/1/tree");
  expect(await contentScroll(page)).not.toBe(before);
  await next.click();
  await expect(page).toHaveURL("/subjects/1/tree/2");
});

test("a subject without concepts leads to the references", async ({ page }) => {
  await mockApi(page, {
    ...answers,
    "GET /api/subjects/1/tree": { themes: [], concepts: [], to_strengthen: [] }
  });
  await page.goto("/subjects/1/tree");
  await expect(
    page.getByRole("link", { name: "Open the references" })
  ).toBeVisible();
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 360, height: 740 }, hasTouch: true });

  test("one theme is on the screen, and small circles go to other themes", async ({
    page
  }) => {
    await mockApi(page, answers);
    await page.goto("/subjects/1/tree");
    const vectors = page.getByRole("tab", { name: "Vectors. 1 of 2" });
    const matrices = page.getByRole("tab", { name: "Matrices. 0 of 2" });
    await expect(vectors).toHaveAttribute("aria-selected", "true");
    await expect(vectors).toHaveCSS("border-bottom-width", "6px");
    await expect(vectors.locator(".q-tab__indicator")).toBeHidden();
    await expect(node(page, "Determinant")).toBeHidden();

    await page.getByRole("button", { name: "Matrix. Opens" }).tap();
    await expect(matrices).toHaveAttribute("aria-selected", "true");
    await expect(node(page, "Matrix")).toBeFocused();
    await expect(node(page, "Matrix")).toBeInViewport();
    await expect(
      page.getByRole("button", { name: "Dot product. Prerequisite" })
    ).toBeVisible();

    await page.goBack();
    await expect(vectors).toHaveAttribute("aria-selected", "true");
  });

  test("a line to another theme is thick and colored if its source is completed", async ({
    page
  }) => {
    let completed = false;
    await mockApi(page, {
      ...answers,
      "GET /api/subjects/1/tree": route =>
        route.fulfill({
          json: {
            ...tree,
            concepts: tree.concepts.with(1, { ...tree.concepts[1]!, completed })
          }
        })
    });
    const line = page.locator(".line-prerequisite");
    const open = async (theme: number, name: string) => {
      await page.goto(`/subjects/1/tree?theme=${theme}`);
      await expect(node(page, name)).toBeVisible();
      await expect(line).toHaveCount(1);
    };
    const grey = "rgb(119, 128, 139)";
    await open(1, "Dot product");
    await expect(line).toHaveCSS("stroke", grey);
    await expect(line).toHaveCSS("stroke-width", "2px");
    await open(2, "Matrix");
    await expect(line).toHaveCSS("stroke", grey);
    await expect(line).toHaveCSS("stroke-width", "2px");

    completed = true;
    await open(1, "Dot product");
    const color = await page
      .getByRole("heading", { name: "Vectors" })
      .evaluate(heading => getComputedStyle(heading).color);
    await expect(line).toHaveCSS("stroke", color);
    await expect(line).toHaveCSS("stroke-width", "4px");
    await open(2, "Matrix");
    await expect(line).toHaveCSS("stroke", color);
    await expect(line).toHaveCSS("stroke-width", "4px");
  });

  test("an unknown theme in the URL shows the default theme", async ({
    page
  }) => {
    await mockApi(page, answers);
    await page.goto("/subjects/1/tree?theme=99");
    await expect(node(page, "Vector")).toBeVisible();
    await expect(page.getByRole("tab", { name: /Vectors/ })).toHaveAttribute(
      "aria-selected",
      "true"
    );
  });

  test("the drawer closes with the Back button and keeps the theme", async ({
    page
  }) => {
    await mockApi(page, answers);
    await page.goto("/subjects/1/tree");
    await page.getByRole("tab", { name: /Matrices/ }).tap();
    await node(page, "Determinant").tap();
    const drawer = page.getByRole("dialog", { name: "Determinant" });
    await expect(drawer).toBeVisible();
    await page.goBack();
    await expect(drawer).toBeHidden();
    await expect(node(page, "Determinant")).toBeVisible();

    await node(page, "Determinant").tap();
    await drawer.getByRole("button", { name: "Close" }).tap();
    await expect(drawer).toBeHidden();
    await expect(page).toHaveURL("/subjects/1/tree?theme=2");
    await page.goBack();
    await expect(page).toHaveURL("/subjects/1/tree");
  });

  test("a swipe shows the next theme", async ({ page }) => {
    await mockApi(page, answers);
    await page.goto("/subjects/1/tree");
    await expect(node(page, "Dot product")).toBeVisible();
    const client = await page.context().newCDPSession(page);
    const touch = (type: "touchStart" | "touchMove" | "touchEnd", x?: number) =>
      client.send("Input.dispatchTouchEvent", {
        type,
        touchPoints: x === undefined ? [] : [{ x, y: 300 }]
      });
    await touch("touchStart", 300);
    for (const x of [270, 220, 160, 100]) await touch("touchMove", x);
    await touch("touchEnd");
    await expect(page.getByRole("tab", { name: /Matrices/ })).toHaveAttribute(
      "aria-selected",
      "true"
    );
  });
});
