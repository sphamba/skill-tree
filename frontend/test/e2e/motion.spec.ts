import { expect, test, type Page } from "@playwright/test";

import { mockApi } from "./mock-api";

const concept = (id: number, theme_id: number, title: string) => ({
  id,
  theme_id,
  title,
  description: "",
  from_sources: true,
  parent_ids: id === 1 ? [] : [1],
  prerequisite_ids: [],
  exercises: 1,
  exercises_passed: 0,
  completed: false,
  content_state: "ready",
  lesson_pages: 2,
  new_information: false
});

/** The first concept opens the two other ones. */
async function openApp(page: Page, path: string) {
  const concepts = ["Vector", "Dot product", "Cross product"].map(
    (title, index) => concept(index + 1, 1, title)
  );
  const exercise = {
    id: 11,
    difficulty: 1,
    answer_type: "multiple_choice",
    text: "Which one is a vector?",
    choices: ["An arrow", "A number"],
    variant: 0,
    attempts: 0,
    passed: false,
    last_attempt_at: null
  };
  const subject = (id: number) => ({
    id,
    title: `Subject ${id}`,
    description: "",
    language: "English",
    icon: null,
    source_ids: [],
    themes: [{ id: 1, title: "Vectors", concepts: 3, concepts_completed: 0 }]
  });
  await mockApi(page, {
    "GET /api/subjects": Array.from({ length: 30 }, (_, index) =>
      subject(index + 1)
    ),
    "GET /api/sources": [],
    "GET /api/ingestions": [],
    "GET /api/subjects/20/tree": route =>
      route.fulfill({
        json: {
          themes: [{ id: 1, title: "Vectors" }],
          to_strengthen: [],
          concepts
        }
      }),
    ...Object.fromEntries(
      concepts.flatMap(item => [
        [`GET /api/concepts/${item.id}`, { ...item, references: [] }],
        [`GET /api/concepts/${item.id}/exercises`, [exercise]],
        [
          `GET /api/concepts/${item.id}/lesson`,
          {
            state: "ready",
            error: null,
            new_information: false,
            id: item.id,
            pages: [1, 2].map(id => ({
              id,
              text: `## Page ${id} of the lesson`,
              illustration: {
                type: "equation",
                alt: "A sum",
                latex: "a+b"
              },
              references: []
            }))
          }
        ]
      ])
    ),
    "POST /api/exercises/11/attempts": route => {
      concepts[0]!.completed = true;
      return route.fulfill({
        status: 201,
        json: {
          score: 1,
          feedback: null,
          references: [],
          solution: {
            answer_type: "multiple_choice",
            text: exercise.text,
            choices: exercise.choices.map((text, index) => ({
              text,
              correct: !index,
              explanation: null
            }))
          }
        }
      });
    }
  });
  await page.goto(path);
}

function collectErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message => {
    if (message.type() === "error") errors.push(message.text());
  });
  return errors;
}

/** Makes each animation 10 times slower, so that a test can act before its end. */
async function slowDown(page: Page) {
  const client = await page.context().newCDPSession(page);
  await client.send("Animation.enable");
  await client.send("Animation.setPlaybackRate", { playbackRate: 0.1 });
}

const treeLink = (page: Page) =>
  page.locator("a[href='/subjects/20/tree']").filter({ visible: true });
const inTransition = (page: Page) =>
  page.evaluate(() =>
    document
      .getAnimations()
      .some(({ effect }) =>
        (effect as KeyframeEffect).pseudoElement?.startsWith(
          "::view-transition"
        )
      )
  );

test("a click works while the page still slides", async ({ page }) => {
  const errors = collectErrors(page);
  await openApp(page, "/subjects/20");
  await expect(treeLink(page)).toBeVisible();
  await slowDown(page);
  await treeLink(page).click();
  const back = page.getByRole("link", { name: "Back to the subjects" });
  await expect(back).toBeVisible();
  await expect.poll(() => inTransition(page)).toBe(true);
  const { x, y, width, height } = (await back.boundingBox())!;
  await page.mouse.click(x + width / 2, y + height / 2);
  await expect(page).toHaveURL("/subjects/20");
  await expect(treeLink(page)).toBeVisible();
  expect(errors).toEqual([]);
});

test("fast navigation gives no error and ends on the last page", async ({
  page
}) => {
  const errors = collectErrors(page);
  await openApp(page, "/subjects/20");
  await treeLink(page).click();
  await expect(page).toHaveURL("/subjects/20/tree");
  await page.evaluate(async () => {
    for (const step of [-1, 1, -1, 1]) {
      history.go(step);
      await new Promise(resolve => setTimeout(resolve, 100));
    }
  });
  await expect(page).toHaveURL("/subjects/20/tree");
  await expect(page.getByRole("button", { name: /^Vector\./ })).toBeVisible();
  await expect
    .poll(() => page.locator("[style*='view-transition-name']").count())
    .toBe(0);
  expect(errors).toEqual([]);
});

test("reduced motion has fades, but no movement", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openApp(page, "/subjects/20");
  await page.evaluate(() => {
    const moves = new Set<string>();
    Object.assign(window, { moves });
    const look = () => {
      for (const { effect } of document.getAnimations()) {
        const time = Number(effect!.getComputedTiming().duration);
        for (const frame of (effect as KeyframeEffect).getKeyframes()) {
          for (const name of ["transform", "translate", "scale"]) {
            if (time > 1 && name in frame) moves.add(`${name} ${frame[name]}`);
          }
        }
      }
      requestAnimationFrame(look);
    };
    look();
  });
  await treeLink(page).click();
  await page.getByRole("button", { name: /^Vector\./ }).click();
  await page.getByRole("link", { name: "Open the lesson" }).click();
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(
    page.getByRole("heading", { name: "Page 2 of the lesson" })
  ).toBeVisible();
  const moves = await page.evaluate(() => [
    ...(window as unknown as { moves: Set<string> }).moves
  ]);
  // The slide of the old page has a distance of 0.
  expect(moves.filter(move => !/none|matrix|translateX\(0/.test(move))).toEqual(
    []
  );
});

test("the tree shows one time that concepts became available", async ({
  page
}) => {
  await openApp(page, "/subjects/20/tree/1");
  await page.getByRole("link", { name: "Do the exercises" }).click();
  await page.getByText("An arrow").click();
  await page.getByRole("button", { name: "Check the answer" }).click();
  await page.getByRole("button", { name: "Show the results" }).click();
  await expect(page.getByText(/You completed the concept/)).toBeVisible();

  const unlocked = page.locator(".concept--unlocked");
  const tree = page.getByRole("link", { name: "Back to the skill tree" });
  await tree.click();
  await expect(unlocked).toHaveCount(2);
  await expect(unlocked).toHaveCount(0);

  await page.getByRole("link", { name: "Open the lesson" }).click();
  await tree.click();
  await expect(page.getByText("1 of 3 concepts completed")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(unlocked).toHaveCount(0);
});

test("the Back button gives the scroll position and the focus", async ({
  page
}) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await openApp(page, "/subjects/20");
  await treeLink(page).scrollIntoViewIfNeeded();
  const scroll = () => page.evaluate(() => Math.round(window.scrollY));
  await expect.poll(scroll).toBeGreaterThan(300);
  const before = await scroll();
  await treeLink(page).click();
  await expect(page).toHaveURL("/subjects/20/tree");
  await page.goBack();
  await expect(treeLink(page)).toBeVisible();
  await expect.poll(scroll).toBe(before);

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/subjects/20/tree/1");
  await page.getByRole("link", { name: "Open the lesson" }).click();
  await expect(page.getByRole("article")).toBeFocused();
  await page.goBack();
  await expect(page.getByRole("complementary")).toBeFocused();
});
