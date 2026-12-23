import { expect, test, type Page, type Route } from "@playwright/test";

import { mockApi } from "./mock-api";

const url = "/subjects/1/ingestions/7";

const node = (id: number, title: string, changes: object = {}) => ({
  id,
  theme_id: 1,
  title,
  description: `The present text of ${title}.`,
  icon: null,
  from_sources: true,
  parent_ids: [],
  prerequisite_ids: [],
  exercises: 5,
  exercises_passed: 0,
  completed: false,
  content_state: "ready",
  lesson_pages: 5,
  new_information: false,
  ...changes
});

const tree = {
  themes: [{ id: 1, title: "Vectors", icon: null }],
  to_strengthen: [],
  concepts: [node(1, "Vector"), node(2, "Dot product", { parent_ids: [1] })]
};

const passage = (page_number: number, start = 0) => ({
  page_number,
  source_part_id: page_number,
  start,
  length: 10
});

const added = (title: string, requires: string[], changes: object = {}) => ({
  title,
  description: `The description of ${title}.`,
  theme: "nt1",
  from_sources: true,
  requires,
  references: [passage(3), passage(3, 20), passage(4)],
  ...changes
});

const emptyDraft = {
  themes: {},
  concepts: {},
  edits: {},
  exercises: [],
  last_key: 0,
  revised: false,
  written: []
};

const draft = {
  ...emptyDraft,
  themes: { nt1: "Matrices" },
  concepts: {
    nc1: added("Matrix", ["c2"]),
    nc2: added("Determinant", ["nc1"]),
    nc3: added("Tensor", ["nc1"], { from_sources: false })
  },
  edits: {
    c2: {
      title: "Inner product",
      description: "The new text of the inner product.",
      from_sources: false,
      requires: [],
      references: [passage(2)]
    }
  },
  exercises: [
    {
      concept: "nc2",
      difficulty: 2,
      question: {
        answer_type: "open",
        text: "Calculate the determinant.",
        reference_answer: "1"
      },
      references: [passage(5)]
    }
  ]
};

const summary = {
  id: 7,
  subject_id: 1,
  source_id: 1,
  step: "review",
  error: null as string | null,
  pages: 24,
  pages_done: 24,
  pages_failed: 0,
  concepts: 2,
  concepts_ready: 2,
  concepts_failed: 0
};

const box = { left: 0.1, top: 0.1, right: 0.9, bottom: 0.2 };

/** A server with one ingestion. A test changes the state, and counts the requests. */
async function mockIngestion(page: Page, changes: object = {}) {
  const state = {
    summary: { ...summary, ...changes },
    draft: draft as object,
    failed_pages: [] as object[],
    tree: tree as object,
    detailRequests: 0,
    progress: { activity: "converting", pages: "" },
    content: [] as object[]
  };
  const action = (change: object) => (route: Route) => {
    Object.assign(state.summary, change);
    return route.fulfill({ json: state.summary });
  };
  await mockApi(page, {
    "GET /api/subjects": [
      {
        id: 1,
        title: "Linear algebra",
        description: "",
        language: "English",
        icon: null,
        source_ids: [1],
        themes: []
      }
    ],
    "GET /api/sources": [
      {
        id: 1,
        title: "Lecture notes",
        kind: "document",
        media_type: "application/pdf",
        pages: 24,
        subject_ids: [1]
      }
    ],
    "GET /api/ingestions": (route: Route) =>
      route.fulfill({ json: [state.summary] }),
    "GET /api/ingestions/7": (route: Route) => {
      state.detailRequests++;
      return route.fulfill({
        json: {
          ...state.summary,
          failed_pages: state.failed_pages,
          draft: state.draft,
          approved: {
            c2: {
              title: "Dot product",
              description: "The present text of Dot product.",
              theme: "t1",
              from_sources: true,
              requires: ["c1"],
              references: []
            }
          }
        }
      });
    },
    "GET /api/ingestions/7/progress": (route: Route) =>
      route.fulfill({ json: state.progress }),
    "GET /api/ingestions/7/content": (route: Route) =>
      route.fulfill({ json: state.content }),
    "GET /api/subjects/1/tree": (route: Route) =>
      route.fulfill({ json: state.tree }),
    "GET /api/concepts/2": {
      ...tree.concepts[1],
      references: [
        {
          source_id: 2,
          source_title: "Older notes",
          source_part_id: 9,
          page_number: 9,
          source_image_id: null,
          text: "",
          boxes: [box]
        }
      ]
    },
    "GET /api/sources/1/pages/3": {
      page_number: 3,
      pages: 24,
      text: "",
      text_boxes: [
        { start: 0, end: 10, box },
        { start: 10, end: 20, box },
        { start: 20, end: 30, box }
      ],
      pictures: []
    },
    "GET /api/sources/1/pages/4": {
      page_number: 4,
      pages: 24,
      text: "",
      text_boxes: [],
      pictures: []
    },
    "GET /api/sources/1/pages/3/image": (route: Route) =>
      route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="800"/>'
      }),
    "POST /api/ingestions/7/approve": action({
      step: "exercises",
      concepts: 4,
      concepts_ready: 1
    }),
    "POST /api/ingestions/7/reject": action({ step: "rejected" }),
    "POST /api/ingestions/7/resume": action({ step: "reading", error: null }),
    "POST /api/ingestions/7/condense": (route: Route) => {
      expect(route.request().postDataJSON()).toEqual({ max_concepts: 1 });
      return action({ step: "condensing" })(route);
    }
  });
  return state;
}

const concept = (page: Page, name: string) =>
  page.getByRole("button", { name: new RegExp(`^${name}\\. (?!Opens|Pre)`) });

test("the tree grows while the app reads, and the draft loads only after a change", async ({
  page
}) => {
  const state = await mockIngestion(page, {
    step: "reading",
    pages: 0,
    pages_done: 0
  });
  state.draft = emptyDraft;
  state.tree = { themes: [], concepts: [], to_strengthen: [] };
  await page.clock.install();
  await page.goto(url);
  await expect(
    page.getByRole("heading", { name: "The app prepares the document" })
  ).toBeVisible();
  await expect(page.getByText("The tree has no concepts yet")).toBeVisible();

  Object.assign(state.summary, { pages: 24, pages_done: 6 });
  state.draft = draft;
  await page.clock.runFor(3000);
  await expect(page.getByText("Pages in the draft: 6 of 24")).toBeVisible();
  await expect(concept(page, "Matrix")).toBeVisible();
  await expect(
    page.getByRole("progressbar", { name: "The app reads the document" })
  ).toHaveAttribute("aria-valuenow", "0.25");
  const requests = state.detailRequests;
  await page.clock.runFor(9000);
  expect(state.detailRequests).toBe(requests);

  Object.assign(state.summary, { pages_done: 24, step: "review" });
  await page.clock.runFor(3000);
  await expect(page.getByRole("status")).toHaveText("Examine the draft");
  await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();
});

test("each page has a dot, and the legend has the numbers", async ({
  page
}) => {
  const state = await mockIngestion(page, {
    step: "reading",
    pages: 0,
    pages_done: 0
  });
  await page.clock.install();
  await page.goto(url);
  await expect(page.getByText("is not known yet")).toBeVisible();
  const section = page.getByRole("button", { name: "Progress of each page" });
  await expect(section).toBeHidden();

  state.progress.pages = `${"c".repeat(10)}${"w".repeat(990)}`;
  await page.clock.runFor(3000);
  await expect(page.getByText("Pages: 10 of 1000")).toBeVisible();
  await expect(
    page.getByRole("progressbar", { name: "The app prepares the document" })
  ).toHaveAttribute("aria-valuenow", "0.01");
  await section.click();
  await expect(page.getByText("Text found: 10")).toBeVisible();
  await expect(page.getByText("Waits: 990")).toBeVisible();
  const dots = page.getByRole("img", { name: "each of the 1000 pages" });
  await dots.locator("[data-dot='950']").hover();
  await expect(page.getByText("Page 951: Waits")).toBeVisible();

  Object.assign(state.summary, { pages: 1000, pages_done: 500 });
  state.progress = {
    activity: "reading",
    pages: `${"d".repeat(499)}f${"p".repeat(450)}${"r".repeat(50)}`
  };
  await page.clock.runFor(3000);
  await expect(page.getByText("In the draft: 499")).toBeVisible();
  await expect(page.getByText("Page 951: Read")).toBeVisible();

  state.summary.error = "The service does not answer.";
  await page.clock.runFor(3000);
  await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();
  await expect(page.getByText("In the draft: 499")).toBeVisible();
});

test("an answer that needs more time than the interval is shown", async ({
  page
}) => {
  await mockIngestion(page);
  let requests = 0;
  let answer = () => {};
  const wait = new Promise<void>(resolve => (answer = resolve));
  await page.clock.install();
  await page.route("**/api/ingestions/7", async route => {
    requests++;
    await wait;
    await route.fallback();
  });
  await page.goto(url);
  await expect.poll(() => requests).toBe(1);
  await page.clock.runFor(9000);
  await page.evaluate(() => fetch("/api/subjects"));
  expect(requests).toBe(1);
  answer();
  await expect(page.getByRole("status")).toHaveText("Examine the draft");
});

test("an action goes to the ingestion of the present URL", async ({ page }) => {
  await mockIngestion(page);
  const other = { ...summary, id: 8, subject_id: 2 };
  await page.route("**/api/ingestions", route =>
    route.fulfill({ json: [summary, other] })
  );
  await page.route("**/api/subjects/2/tree", route =>
    route.fulfill({ json: { themes: [], concepts: [], to_strengthen: [] } })
  );
  await page.route("**/api/ingestions/8", route =>
    route.fulfill({
      json: {
        ...other,
        failed_pages: [],
        draft: { ...draft, concepts: { nc1: added("Tissue", []) }, edits: {} },
        approved: {}
      }
    })
  );
  await page.goto("/subjects/2/ingestions/8");
  await expect(concept(page, "Tissue")).toBeVisible();
  await page.evaluate(path => {
    history.pushState({ ...history.state, position: 9 }, "", path);
    history.pushState({ ...history.state, position: 10 }, "", path);
    history.back();
  }, url);
  await expect(page).toHaveURL(url);
  await expect(concept(page, "Matrix")).toBeVisible();
  await expect(concept(page, "Tissue")).toBeHidden();
  const request = page.waitForRequest("**/approve");
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("button", { name: "Approve the draft" }).click();
  expect((await request).url()).toContain("/api/ingestions/7/approve");
});

test("the review shows the numbers, the changes and the sources", async ({
  page
}) => {
  await mockIngestion(page);
  await page.goto(url);
  await expect(page.locator("dl")).toHaveText(
    /New concepts\s*2\s*Changed concepts\s*1\s*New themes\s*1\s*Exercises from the document\s*1\s*Concepts only mentioned\s*1/
  );
  await expect(concept(page, "Inner product")).toHaveAccessibleName(
    "Inner product. Changed. Needs Vector"
  );

  const item = page.getByRole("button", { name: "Inner product Title" });
  await item.click();
  const changed = page.getByRole("region", { name: "Inner product" });
  await expect(changed.getByText("The present text of")).toBeVisible();
  await expect(changed.getByText("The new text of")).toBeVisible();
  await expect(changed.getByText("Older notes")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(changed).toBeHidden();
  await expect(item).toBeFocused();

  await concept(page, "Determinant").click();
  await expect(page).toHaveURL(`${url}?concept=nc2`);
  const panel = page.getByRole("region", { name: "Determinant" });
  await expect(panel.getByText("Calculate the determinant.")).toBeVisible();
  await panel.getByRole("button", { name: "Matrix New" }).click();
  await expect(page.getByRole("region", { name: "Matrix" })).toBeVisible();
  await page.goBack();
  await expect(panel).toBeVisible();

  await panel.getByText("Page 3", { exact: true }).click();
  const viewer = page.getByRole("dialog", { name: "Lecture notes" });
  await expect(viewer.getByText("Page 3 of 24")).toBeVisible();
  const boxes = viewer.locator(".source-viewer__box");
  await expect(boxes).toHaveCount(2);
  await viewer.getByRole("slider", { name: "Page" }).press("ArrowRight");
  await expect(viewer.getByText("Page 4 of 24")).toBeVisible();
  await expect(boxes).toHaveCount(0);
  await viewer.getByRole("button", { name: "Go to the referenced" }).click();
  await expect(viewer.getByText("Page 3 of 24")).toBeVisible();
  await expect(boxes).toHaveCount(2);
});

test("the user condenses the draft with the keyboard", async ({ page }) => {
  await mockIngestion(page);
  await page.goto(url);
  await page.getByRole("button", { name: "Condense" }).click();
  const dialog = page.getByRole("dialog", { name: "Condense the draft" });
  const slider = dialog.getByRole("slider");
  await expect(slider).toHaveAttribute("aria-valuemax", "2");
  await slider.press("Home");
  await dialog.getByRole("button", { name: "Condense" }).click();
  await expect(
    page.getByRole("heading", { name: "The app condenses the draft" })
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toBeHidden();
});

test("the approval starts the lessons, and the page shows their progress", async ({
  page
}) => {
  const state = await mockIngestion(page);
  await page.clock.install();
  await page.goto(url);
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("button", { name: "Approve the draft" }).click();
  await expect(page.getByText("Ready: 1 of 4 concepts")).toBeVisible();
  await expect(page.getByText("You can leave this page")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Open the skill tree" })
  ).toHaveAttribute("href", "/subjects/1/tree");

  state.tree = {
    ...tree,
    concepts: [tree.concepts[0], node(5, "Matrix", { content_state: "failed" })]
  };
  Object.assign(state.summary, { concepts_ready: 3, concepts_failed: 1 });
  await page.clock.runFor(3000);
  await expect(page.getByText("Ready: 3 of 4 concepts")).toBeVisible();
  await expect(page.getByRole("link", { name: "Matrix" })).toHaveAttribute(
    "href",
    "/subjects/1/tree/5"
  );

  state.summary.error = "The service does not answer.";
  await page.clock.runFor(3000);
  await expect(page.getByRole("status")).toHaveText("The ingestion is paused");
  await expect(page.getByText("The service does not answer.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();
});

test("each concept has a dot, and the page shows the concepts in work", async ({
  page
}) => {
  // The pointer stays on the same dot if the section does not move.
  await page.emulateMedia({ reducedMotion: "reduce" });
  const state = await mockIngestion(page, {
    step: "exercises",
    concepts: 4,
    concepts_ready: 1
  });
  const item = (id: number, title: string, name: string, diagrams = 0) => ({
    id,
    title,
    state: name,
    diagrams,
    diagrams_done: diagrams && 2
  });
  state.content = [
    {
      id: 1,
      title: "Vectors",
      concepts: [item(1, "Vector", "ready"), item(2, "Dot product", "lesson")]
    },
    {
      id: 2,
      title: "Matrices",
      concepts: [
        item(3, "Matrix", "diagrams", 6),
        item(4, "Determinant", "waiting")
      ]
    }
  ];
  await page.clock.install();
  await page.goto(url);
  const now = page.getByRole("listitem");
  await expect(now).toHaveText([
    /Dot product\s*Writes the lesson/,
    /Matrix\s*Draws the diagrams: 2 of 6/
  ]);
  const section = page.getByRole("button", {
    name: "Progress of each concept"
  });
  await expect(section).toHaveAttribute("aria-expanded", "false");
  await section.click();
  await expect(page.getByText("Waits: 1")).toBeVisible();
  const dots = page.getByRole("img", { name: "each of the 4 concepts" });
  await expect(dots).toContainText("Matrices");
  await dots.locator("[data-dot='2']").hover();
  await expect(
    page.getByText("Draws the diagrams: 2 of 6. Matrix")
  ).toBeVisible();

  Object.assign(state.summary, {
    concepts_failed: 1,
    error: "The service does not answer."
  });
  Object.assign(state.content[1]!, {
    concepts: [item(3, "Matrix", "failed"), item(4, "Determinant", "waiting")]
  });
  await page.clock.runFor(3000);
  // The dots move up when this list disappears.
  await expect(page.getByRole("heading", { name: "Now" })).toBeHidden();
  await dots.locator("[data-dot='2']").hover();
  await expect(page.getByText("Failed. Matrix")).toBeVisible();

  Object.assign(state.summary, { concepts_ready: 3, error: null });
  await page.reload();
  await expect(page.getByRole("status")).toHaveText("The app draws the icons");
});

test("the user must confirm that the draft is lost", async ({ page }) => {
  await mockIngestion(page, { step: "reading", pages_done: 3 });
  await page.goto(url);
  await page.getByRole("button", { name: "Stop" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("The draft is lost");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
  await expect(
    page.getByRole("heading", { name: "The app reads the document" })
  ).toBeVisible();
  await page.getByRole("button", { name: "Stop" }).click();
  await dialog.getByRole("button", { name: "Stop and reject" }).click();
  await expect(
    page.getByRole("heading", { name: "You rejected the draft" })
  ).toBeVisible();
});

test("failed pages show their reason, and the app can read them again", async ({
  page
}) => {
  const state = await mockIngestion(page, {
    pages_done: 23,
    pages_failed: 1
  });
  state.failed_pages = [{ page_number: 11, error: "The answer is empty." }];
  await page.goto(url);
  await expect(page.getByText("Page 11. The answer is empty.")).toBeVisible();
  state.failed_pages = [];
  state.summary.pages_failed = 0;
  await page.getByRole("button", { name: "Read the page again" }).click();
  await expect(page.getByText("Pages in the draft: 23 of 24")).toBeVisible();
  await expect(page.getByText("Page 11.")).toBeHidden();
});

test("a paused ingestion shows its error and resumes", async ({ page }) => {
  await mockIngestion(page, {
    step: "reading",
    pages_done: 6,
    error: "The service does not answer."
  });
  await page.goto(url);
  await expect(page.getByText("The service does not answer.")).toBeVisible();
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(
    page.getByRole("heading", { name: "The app reads the document" })
  ).toBeVisible();
});

test("an action that fails keeps the draft and shows the reason", async ({
  page
}) => {
  await mockIngestion(page);
  await page.route("**/api/ingestions/7/approve", route =>
    route.fulfill({ status: 409, json: { detail: "The draft changed." } })
  );
  await page.goto(url);
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("button", { name: "Approve the draft" }).click();
  await expect(page.getByRole("alert")).toContainText("The draft changed.");
  await expect(
    page.getByRole("button", { name: "Approve", exact: true })
  ).toBeEnabled();
});

test("an ingestion that does not exist and a load error have their own text", async ({
  page
}) => {
  await mockIngestion(page, { id: 8 });
  await page.goto(url);
  await expect(page.getByText("This ingestion does not exist")).toBeVisible();

  await page.route("**/api/ingestions", route => route.abort());
  await page.goto(url);
  await expect(page.getByRole("alert")).toContainText("cannot connect");
  await page.unroute("**/api/ingestions");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("This ingestion does not exist")).toBeVisible();
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 360, height: 740 }, hasTouch: true });

  test("the summary has its own tab, and a drawer shows a concept", async ({
    page
  }) => {
    await mockIngestion(page);
    await page.goto(url);
    await page.getByRole("tab", { name: "Matrices. New" }).tap();
    await concept(page, "Determinant").tap();
    const drawer = page.getByRole("dialog", { name: "Determinant" });
    await expect(drawer).toBeVisible();
    await page.goBack();
    await expect(drawer).toBeHidden();
    await expect(concept(page, "Determinant")).toBeVisible();

    await page.getByRole("tab", { name: "Summary" }).tap();
    await page.getByRole("button", { name: "Inner product Title" }).tap();
    const changed = page.getByRole("dialog", { name: "Inner product" });
    await changed.getByRole("button", { name: "Close" }).tap();
    await expect(changed).toBeHidden();
    await expect(page.locator("dl")).toBeVisible();
    await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();
  });
});
