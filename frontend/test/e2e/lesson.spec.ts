import { expect, test, type Page } from "@playwright/test";

import { mockApi } from "./mock-api";

const concept = (id: number, title: string, changes: object = {}) => ({
  id,
  theme_id: 1,
  title,
  description: `The description of ${title}.`,
  icon: null,
  from_sources: true,
  parent_ids: [],
  prerequisite_ids: [],
  exercises: 5,
  exercises_passed: 0,
  completed: false,
  content_state: "ready",
  lesson_pages: 3,
  new_information: false,
  ...changes
});

const references = [
  {
    source_id: 1,
    source_title: "Lecture notes",
    source_part_id: 1,
    page_number: 3,
    boxes: []
  }
];
const lessonPages = (heading: string, firstId = 1) => [
  {
    id: firstId,
    text: `## ${heading}\n\nIt moves each [vector](concept:4) of the plane.`,
    illustration: {
      type: "diagram",
      alt: "A square and a parallelogram",
      source:
        '<svg viewBox="0 0 400 300"><rect x="50" y="50" width="200" height="200" fill="var(--drawing-theme)"/></svg>'
    },
    references
  },
  {
    id: firstId + 1,
    text: "## The rule\n\nThe sum stays a sum.",
    illustration: {
      type: "equation",
      alt: "The map of a sum",
      latex: `f(${Array.from({ length: 30 }, (_, i) => `x_{${i}}`).join("+")})`
    },
    references: []
  },
  {
    id: firstId + 2,
    text: "## A picture\n\nThe grid lines stay parallel.",
    illustration: {
      type: "image",
      alt: "A grid before and after the map",
      source_id: 1,
      source_image_id: 7
    },
    references
  }
];
const ready = {
  state: "ready",
  error: null as string | null,
  new_information: false,
  id: 1 as number | null,
  pages: lessonPages("A linear map")
};
const none = { ...ready, state: "none", id: null, pages: [] };

/** Gives the lesson of concept 5, which a test can change, and the sent instructions. */
async function openLesson(page: Page, path = "", first: object = ready) {
  const server = { lesson: first, instructions: [] as string[] };
  await mockApi(page, {
    "GET /api/subjects/2/tree": {
      themes: [{ id: 1, title: "Matrices", icon: null }],
      to_strengthen: [],
      concepts: [
        concept(4, "Vector"),
        concept(5, "Linear map", { parent_ids: [4] }),
        concept(6, "Rotation", { from_sources: false })
      ]
    },
    "GET /api/concepts/5/lesson": route =>
      route.fulfill({ json: server.lesson }),
    "GET /api/concepts/6/lesson": ready,
    "POST /api/concepts/5/lesson": route => {
      server.instructions.push(route.request().postDataJSON().instruction);
      server.lesson = { ...server.lesson, state: "writing", error: null };
      return route.fulfill({ status: 202, json: server.lesson });
    },
    "GET /api/sources/1/pages/3": { pages: 9, text_boxes: [], pictures: [] },
    "GET /api/sources/1/pages/4": { pages: 9, text_boxes: [], pictures: [] },
    "GET /api/sources/1/images/7": route =>
      route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="300"/>'
      })
  });
  await page.goto(`/subjects/2/concepts/5/lesson${path}`);
  return server;
}

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
const heading = (page: Page, name: string) =>
  page.getByRole("heading", { level: 2, name });

test("the learner reads the pages with the buttons, the dots and the keyboard", async ({
  page
}) => {
  await openLesson(page);
  await expect(heading(page, "A linear map")).toBeVisible();
  await expect(
    page.getByRole("img", { name: "A square and a parallelogram" })
  ).toBeVisible();
  await expect(page.getByText("It is easier to learn first")).toContainText(
    "Vector"
  );
  await expect(button(page, "Previous page")).toBeDisabled();
  await page.keyboard.press("ArrowLeft");

  await expect(page.getByText("Lecture notes")).toBeHidden();
  await button(page, 'Expand "References"').click();
  await page.getByText("Lecture notes").click();
  await expect(page.getByRole("dialog")).toContainText("Page 3 of 9");
  await expect(page.locator(".q-dialog__inner")).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("dialog")).toContainText("Page 4 of 9");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await page.getByText("Lecture notes").click();
  await expect(page.getByRole("dialog")).toContainText("Page 3 of 9");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(page).toHaveURL("/subjects/2/concepts/5/lesson");

  await button(page, "Next page").click();
  await expect(page).toHaveURL("/subjects/2/concepts/5/lesson/2");
  await expect(
    page.getByRole("article", { name: "Page 2 of 3" })
  ).toBeFocused();
  await expect(page.getByRole("group", { name: "The map" })).toBeVisible();
  await expect(page.getByText("It is easier to learn first")).toBeHidden();

  await page.keyboard.press("ArrowRight");
  await expect(heading(page, "A picture")).toBeVisible();
  await expect(
    page.getByRole("img", { name: "A grid before and after the map" })
  ).toHaveJSProperty("naturalWidth", 600);
  await expect(button(page, "Next page")).toBeHidden();
  await expect(
    page.getByRole("link", { name: "Do the exercises" })
  ).toHaveAttribute("href", "/subjects/2/concepts/5/exercises");

  await page.goBack();
  await expect(heading(page, "The rule")).toBeVisible();
  await page.getByRole("link", { name: "Page 1 of 3" }).click();
  await expect(heading(page, "A linear map")).toBeVisible();
  await expect(page.getByRole("link", { name: "Page 1 of 3" })).toHaveAttribute(
    "aria-current",
    "page"
  );
});

test("a picture opens in a layer with zoom, and the focus comes back", async ({
  page
}) => {
  // The sizes are those of a picture that does not grow.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openLesson(page);
  const open = page.getByRole("button", { name: /^Open larger: A square/ });
  await open.press("Enter");
  const layer = page.getByRole("dialog", { name: "A square" });
  const picture = layer.getByRole("img", { name: "A square" });
  await expect(button(page, "Close")).toBeFocused();
  const width = async () => Math.round((await picture.boundingBox())!.width);
  const full = await width();
  await button(page, "Zoom in").click();
  await expect.poll(width).toBe(Math.round(full * 1.5));
  await page.keyboard.press("-");
  await page.keyboard.press("-");
  await expect.poll(width).toBe(full);
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Escape");
  await expect(layer).toBeHidden();
  await expect(open).toBeFocused();
  await expect(page).toHaveURL("/subjects/2/concepts/5/lesson");

  await open.click();
  await page.mouse.move(640, 300);
  await page.mouse.wheel(0, -400);
  await expect.poll(width).toBeGreaterThan(full * 2);
  const { x } = (await picture.boundingBox())!;
  await page.mouse.down();
  await page.mouse.move(700, 300, { steps: 3 });
  await page.mouse.up();
  await expect
    .poll(async () => Math.round((await picture.boundingBox())!.x))
    .toBe(Math.round(x + 60));
  await page.mouse.dblclick(640, 300);
  await expect.poll(width).toBe(full);
  await page.mouse.click(10, 300);
  await expect(layer).toBeHidden();
});

test("the page of a source opens in a layer above its dialog", async ({
  page
}) => {
  await openLesson(page);
  await page.route("**/pages/3/image", route =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="800"/>'
    })
  );
  await button(page, 'Expand "References"').click();
  await page.getByText("Lecture notes").click();
  const open = page.getByRole("button", { name: "Open larger: Page 3 of" });
  await open.click();
  const layer = page.getByRole("dialog", { name: "Page 3 of Lecture notes" });
  await expect(layer).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(layer).toBeHidden();
  await expect(open).toBeFocused();
  await expect(page.getByText("Page 3 of 9")).toBeVisible();
});

test("the content can be selected, and the interface cannot", async ({
  page
}) => {
  await openLesson(page);
  await expect(page.getByText("It moves each")).toHaveCSS(
    "user-select",
    "auto"
  );
  for (const name of ["Next page", "Rewrite lesson"]) {
    await expect(button(page, name)).toHaveCSS("user-select", "none");
  }
  await expect(page.locator(".q-header")).toHaveCSS("user-select", "none");
});

test("the fonts come from the app", async ({ page }) => {
  const origins = new Set<string>();
  page.on("request", request => origins.add(new URL(request.url()).origin));
  await openLesson(page);
  await expect(heading(page, "A linear map")).toBeVisible();
  const loaded = await page.evaluate(async () => {
    const fonts = await document.fonts.ready;
    return [...fonts]
      .filter(({ status }) => status === "loaded")
      .map(({ family }) => family.replaceAll('"', ""));
  });
  expect(loaded).toEqual(
    expect.arrayContaining(["TeX Gyre Adventor", "Noto Sans"])
  );
  expect([...origins]).toEqual([new URL(page.url()).origin]);
});

test("a link shows the concept, and asks before it leaves the lesson", async ({
  page
}) => {
  await openLesson(page);
  const link = page
    .getByRole("article")
    .getByRole("link", { name: "vector", exact: true });
  await link.press("Enter");
  const card = page.getByRole("dialog", { name: "Vector" });
  await expect(card).toContainText("The description of Vector.");
  await expect(card).toContainText("Available");
  await page.keyboard.press("Escape");
  await expect(card).toBeHidden();
  await expect(link).toBeFocused();

  await link.click();
  await button(page, "Open in the skill tree").click();
  await button(page, "Stay").click();
  await expect(card).toBeVisible();
  await button(page, "Open in the skill tree").click();
  // The first dialog can still be on its way out.
  await button(page, "Leave").last().click();
  await expect(page).toHaveURL("/subjects/2/tree/4");
});

test("the focus goes to the lesson of a different concept", async ({
  page
}) => {
  await openLesson(page);
  await page.route("**/api/concepts/4/lesson", route =>
    route.fulfill({ json: { ...ready, pages: lessonPages("A vector", 21) } })
  );
  await page
    .getByText("It is easier to learn first")
    .getByRole("link", { name: "Vector" })
    .click();
  await expect(heading(page, "A vector")).toBeVisible();
  await expect(
    page.getByRole("article", { name: "Page 1 of 3" })
  ).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect(page).toHaveURL("/subjects/2/concepts/4/lesson/2");
});

test("the old lesson stays until the new one is ready", async ({ page }) => {
  const server = await openLesson(page, "/2", {
    ...ready,
    new_information: true
  });
  await expect(
    page.getByText("New information about this concept is available")
  ).toBeVisible();
  await button(page, "Rewrite lesson").first().click();
  const field = page.getByLabel("What do you want to change?");
  await expect(field).toHaveAttribute("maxlength", "500");
  await field.fill("Use shorter pages.");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Rewrite" })
    .click();
  await expect(page.getByText("The model writes new content.")).toBeVisible();
  await expect(page.getByRole("dialog")).toBeHidden();
  expect(server.instructions).toEqual(["Use shorter pages."]);
  await expect(button(page, "Rewrite lesson")).toBeDisabled();
  await expect(heading(page, "The rule")).toBeVisible();

  server.lesson = { ...ready, pages: lessonPages("The new lesson", 11) };
  await expect(heading(page, "The new lesson")).toBeVisible();
  await expect(page).toHaveURL("/subjects/2/concepts/5/lesson/1");
  await expect(page.getByText("The new content is ready.")).toBeVisible();
});

test("the learner hides the note about new information", async ({ page }) => {
  const server = await openLesson(page, "/2", {
    ...ready,
    new_information: true
  });
  await page.route("**/api/concepts/5/new-information", route => {
    expect(route.request().method()).toBe("DELETE");
    server.lesson = ready;
    return route.fulfill({ status: 204 });
  });
  const note = page.getByText(
    "New information about this concept is available"
  );
  await expect(note).toBeVisible();
  await button(page, "Hide").click();
  await expect(note).toBeHidden();
  await expect(heading(page, "The rule")).toBeVisible();
  await expect(
    page.getByRole("article", { name: "Page 2 of 3" })
  ).toBeFocused();
});

test("a report corrects a page, and the learner stays on it", async ({
  page
}) => {
  const server = await openLesson(page, "/2");
  const reports: object[] = [];
  await page.route("**/api/concepts/5/lesson/report", route => {
    reports.push(route.request().postDataJSON());
    server.lesson = { ...server.lesson, state: "writing", correcting: true };
    return route.fulfill({ status: 202, json: server.lesson });
  });
  const report = async () => {
    await button(page, "Report an error").click();
    const send = button(page, "Send the report");
    await expect(send).toBeDisabled();
    await page.getByLabel("What is wrong?").fill("The sum is wrong.");
    await send.click();
    await expect(
      page.getByText("The model examines your report")
    ).toBeVisible();
    await expect(button(page, "Report an error")).toBeDisabled();
  };
  await report();
  expect(reports).toEqual([{ page_id: 2, text: "The sum is wrong." }]);
  const [first, second, third] = lessonPages("A linear map");
  const pages = [
    first,
    { ...second, id: 12, text: "## The rule\n\nThe corrected text." },
    third
  ];
  server.lesson = { ...ready, pages };
  await expect(page.getByText("The corrected text.")).toBeVisible();
  await expect(page.getByText("The lesson is corrected.")).toBeVisible();
  await expect(page).toHaveURL("/subjects/2/concepts/5/lesson/2");

  await report();
  server.lesson = { ...ready, pages };
  await expect(page.getByText("The model found no error")).toBeVisible();
});

test("a missing lesson can be written, also after a failure", async ({
  page
}) => {
  const server = await openLesson(page, "", none);
  await button(page, "Write the lesson").click();
  await expect(heading(page, "The model writes this lesson")).toBeVisible();
  server.lesson = {
    ...none,
    state: "failed",
    error: "The LLM did not answer."
  };
  await expect(page.getByRole("alert")).toContainText("did not answer");
  await button(page, "Try again").click();
  await expect(heading(page, "The model writes this lesson")).toBeVisible();
  server.lesson = ready;
  await expect(heading(page, "A linear map")).toBeVisible();
  expect(server.instructions).toEqual(["", ""]);
});

test("a failure keeps the old lesson", async ({ page }) => {
  await openLesson(page, "", {
    ...ready,
    state: "failed",
    error: "The LLM did not answer."
  });
  await expect(page.getByRole("alert")).toContainText("did not answer");
  await expect(heading(page, "A linear map")).toBeVisible();
  await button(page, "Try again").click();
  await expect(page.getByText("The model writes new content.")).toBeVisible();
});

test("an unknown page, an unknown concept and a load error have a way back", async ({
  page
}) => {
  await openLesson(page, "/9");
  await expect(heading(page, "This lesson has no page 9")).toBeVisible();
  await page.getByRole("link", { name: "Go to the first page" }).click();
  await expect(heading(page, "A linear map")).toBeVisible();

  await page.goto("/subjects/2/concepts/99/lesson");
  await expect(
    heading(page, "This subject does not have this concept")
  ).toBeVisible();

  await page.route("**/api/concepts/5/lesson", route => route.abort());
  await page.goto("/subjects/2/concepts/5/lesson");
  await expect(page.getByRole("alert")).toContainText("cannot connect");
  await page.unroute("**/api/concepts/5/lesson");
  await button(page, "Try again").click();
  await expect(heading(page, "A linear map")).toBeVisible();
});

test("each page of a concept without a source has a mark", async ({ page }) => {
  await openLesson(page);
  await page.goto("/subjects/2/concepts/6/lesson/2");
  await expect(
    page.getByText("Your documents do not explain this concept.")
  ).toBeVisible();
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 360, height: 740 }, hasTouch: true });

  test("the header shows the title without the icon", async ({ page }) => {
    await openLesson(page);
    await expect(heading(page, "A linear map")).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const icon = page.locator(".q-header .q-avatar");
    await expect(icon).toHaveCount(0);
    await page.setViewportSize({ width: 1280, height: 740 });
    await expect(icon).toBeVisible();
  });

  test("the footer has one row, also with 12 pages", async ({ page }) => {
    const pages = [1, 4, 7, 10].flatMap(id => lessonPages("A linear map", id));
    await openLesson(page, "/9", { ...ready, pages });
    const present = page.getByRole("link", { name: "Page 9 of 12" });
    await expect(present).toBeInViewport({ ratio: 1 });
    const footer = page.locator(".q-footer");
    expect((await footer.boundingBox())!.height).toBeLessThan(70);
    expect((await present.boundingBox())!.width).toBeGreaterThanOrEqual(44);
    await button(page, "Previous page").tap();
    await expect(page.getByRole("link", { name: "Page 8 of" })).toBeInViewport({
      ratio: 1
    });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth)
    ).toBe(360);
  });

  test("only the content between the header and the footer scrolls", async ({
    page
  }) => {
    const pages = lessonPages("A linear map").map(item => ({
      ...item,
      text: item.text + "\n\nThe grid lines stay parallel.".repeat(20),
      references
    }));
    await openLesson(page, "", { ...ready, pages });
    const content = page.locator(".lesson-content");
    const footer = page.locator(".q-footer");
    const expectFixedPage = async () => {
      expect(
        await page.evaluate(() => {
          const { scrollHeight } = document.documentElement;
          return [scrollHeight - window.innerHeight, window.scrollY];
        })
      ).toEqual([0, 0]);
      await expect(footer).toBeInViewport({ ratio: 1 });
    };
    const toEnd = () =>
      page.getByText("Report an error").scrollIntoViewIfNeeded();

    await button(page, 'Expand "References"').tap();
    await expect(page.getByText("Lecture notes")).toBeVisible();
    await toEnd();
    await expectFixedPage();
    await button(page, 'Collapse "References"').tap();
    await expect(page.getByText("Lecture notes")).toBeHidden();
    await expectFixedPage();

    await toEnd();
    await button(page, "Next page").tap();
    await expect(heading(page, "The rule")).toBeAttached();
    await expect(content).toHaveJSProperty("scrollTop", 0);
    await expectFixedPage();
    await page.keyboard.press("PageDown");
    await expect
      .poll(() => content.evaluate(({ scrollTop }) => scrollTop))
      .toBeGreaterThan(100);

    await button(page, "Next page").tap();
    await expect(
      page.getByRole("link", { name: "Do the exercises" })
    ).toBeVisible();
    await expect(content).toHaveJSProperty("scrollTop", 0);
    await expectFixedPage();
  });

  test("two fingers zoom a picture, but not the page", async ({ page }) => {
    // The sizes are those of a picture that does not grow.
    await page.emulateMedia({ reducedMotion: "reduce" });
    await openLesson(page);
    await expect(heading(page, "A linear map")).toBeVisible();
    const client = await page.context().newCDPSession(page);
    const pinch = async (y: number) => {
      const touch = (type: "touchStart" | "touchMove" | "touchEnd", gap = 0) =>
        client.send("Input.dispatchTouchEvent", {
          type,
          touchPoints: gap
            ? [
                { x: 180 - gap, y, id: 1 },
                { x: 180 + gap, y, id: 2 }
              ]
            : []
        });
      await touch("touchStart", 30);
      for (const gap of [40, 60, 90]) await touch("touchMove", gap);
      await touch("touchEnd");
    };
    const pageScale = () => page.evaluate(() => window.visualViewport!.scale);
    await pinch(500);
    await pinch(200);
    expect(await pageScale()).toBe(1);

    await page.getByRole("button", { name: /^Open larger/ }).tap();
    const picture = page.getByRole("dialog").getByRole("img");
    await expect(picture).toBeVisible();
    const before = (await picture.boundingBox())!.width;
    await pinch(330);
    await expect
      .poll(async () => (await picture.boundingBox())!.width / before)
      .toBeCloseTo(3, 1);
    expect(await pageScale()).toBe(1);
    await button(page, "Close").tap();
    await expect(page.getByRole("dialog")).toBeHidden();
  });

  test("a concept opens in a drawer", async ({ page }) => {
    await openLesson(page);
    await page
      .getByRole("article")
      .getByRole("link", { name: "vector", exact: true })
      .tap();
    const card = page.getByRole("dialog").locator(".q-card");
    await expect(card).toBeVisible();
    await expect
      .poll(async () => {
        const { y, height } = (await card.boundingBox())!;
        return Math.round(y + height);
      })
      .toBe(740);
  });
});
