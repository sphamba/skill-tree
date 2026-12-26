import { expect, test, type Page } from "@playwright/test";

import { contentScroll, pageContent } from "./fixed-page";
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
  description: "",
  from_sources: true,
  parent_ids: [] as number[],
  prerequisite_ids: [] as number[],
  exercises: 1,
  exercises_passed: 0,
  completed: false,
  content_state: "ready",
  lesson_pages: 1,
  new_information: false,
  ...changes
});

const done = { completed: true, exercises_passed: 1 };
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

/**
 * "Dot product" opens "Cross product", if it is there, and "Matrix". An answer to its
 * exercise completes it, unless `completes` is false.
 */
async function mockTree(
  page: Page,
  { withChild = true, completes = true } = {}
) {
  const concepts = [
    concept(1, 1, "Vector", done),
    concept(2, 1, "Dot product", { parent_ids: [1] }),
    concept(3, 1, "Norm", { parent_ids: [1], ...done }),
    concept(5, 2, "Matrix", { prerequisite_ids: [2] }),
    concept(6, 2, "Determinant", { parent_ids: [5], prerequisite_ids: [2] })
  ];
  if (withChild) {
    concepts.push(
      concept(4, 1, "Cross product", { parent_ids: [2, 3] }),
      concept(7, 1, "Volume", { parent_ids: [4] }),
      concept(8, 1, "Basis", { parent_ids: [7] })
    );
  }
  await mockApi(page, {
    "GET /api/subjects": [
      {
        id: 1,
        title: "Linear algebra",
        description: "",
        language: "English",
        icon: null,
        source_ids: [],
        themes: []
      }
    ],
    "GET /api/sources": [],
    "GET /api/ingestions": [],
    "GET /api/subjects/1/tree": route =>
      route.fulfill({
        json: {
          themes: [
            { id: 1, title: "Vectors" },
            { id: 2, title: "Matrices" }
          ],
          to_strengthen: [],
          concepts
        }
      }),
    "GET /api/concepts/2/exercises": [exercise],
    "POST /api/exercises/11/attempts": route => {
      Object.assign(concepts[1]!, completes ? done : {});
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
}

async function answer(page: Page) {
  await page.getByText("An arrow").click();
  await page.getByRole("button", { name: "Check the answer" }).click();
  await page.getByRole("button", { name: "Show the results" }).click();
  await expect(
    page.getByText(/You completed the concept|To complete this concept/)
  ).toBeVisible();
}

const EXERCISES = "/subjects/1/concepts/2/exercises";
const node = (page: Page, name: string) =>
  page.getByRole("button", { name: new RegExp(`^${name}\\. (?!Opens|Pre)`) });
const treeLink = (page: Page) =>
  page.getByRole("link", { name: "Skill tree", exact: true });
const filling = (page: Page) => page.locator(".circle--fill");

/** Keeps the look of the tree in each frame. */
const record = (page: Page) =>
  page.evaluate(() => {
    const frames: object[] = [];
    Object.assign(window, { frames });
    const classOf = (id: number) =>
      document.querySelector(`[data-concept="${id}"]`)?.className ?? "";
    const look = () => {
      if (classOf(2)) {
        frames.push({
          fills: !!document.querySelector(".circle--fill"),
          waves: document.querySelectorAll("mask").length,
          isFilled: classOf(2).includes("concept--filled"),
          isOpen: classOf(4).includes("concept--available"),
          reached: document.querySelectorAll(".line--reached:not([mask])")
            .length,
          dots: [...document.querySelectorAll("svg > .line-prerequisite")].map(
            line => {
              const style = getComputedStyle(line);
              const [dash, gap] = style.strokeDasharray.split(", ");
              return {
                period: parseFloat(dash!) + parseFloat(gap!),
                center:
                  parseFloat(dash!) / 2 - parseFloat(style.strokeDashoffset)
              };
            }
          )
        });
      }
      requestAnimationFrame(look);
    };
    look();
  });
interface Frame {
  fills: boolean;
  waves: number;
  isFilled: boolean;
  isOpen: boolean;
  reached: number;
  dots: { period: number; center: number }[];
}
const recorded = (page: Page) =>
  page.evaluate(() => (window as unknown as { frames: Frame[] }).frames);

/** The distance between a concept and the middle of the page content. */
const distance = (page: Page, name: string) =>
  node(page, name).evaluate(element => {
    const middle = (item: Element) => {
      const { top, height } = item.getBoundingClientRect();
      return top + height / 2;
    };
    return Math.abs(
      middle(element) - middle(element.closest(".page-content")!)
    );
  });

test.describe("on a desktop", () => {
  test.use({ viewport: { width: 1280, height: 500 } });

  test("the tree shows a completion part by part, one time, then goes to the next concept", async ({
    page
  }) => {
    await mockTree(page);
    await page.goto("/subjects/1/tree/2");
    await page.getByRole("link", { name: "Do the exercises" }).click();
    await answer(page);
    await record(page);
    await treeLink(page).click();
    await expect(page).toHaveURL("/subjects/1/tree");
    await expect(node(page, "Dot product")).toBeFocused();
    expect(await distance(page, "Dot product")).toBeLessThan(5);
    await expect(node(page, "Cross product")).toHaveAccessibleName(
      /Next concept\. Available/
    );
    await expect(filling(page)).toBeVisible();
    await expect(filling(page)).toBeHidden();
    await expect.poll(() => distance(page, "Cross product")).toBeLessThan(5);
    await expect(page).toHaveURL("/subjects/1/tree");
    await expect(page.getByRole("complementary")).toBeHidden();

    const frames = await recorded(page);
    const first = (test: (frame: Frame) => boolean) => frames.findIndex(test);
    const [fill, wave, open] = [
      first(({ fills }) => fills),
      first(({ waves }) => waves > 0),
      first(({ isOpen }) => isOpen)
    ];
    expect(fill).toBeGreaterThan(0);
    expect(wave).toBeGreaterThan(fill);
    expect(open).toBeGreaterThan(wave);
    expect(first(({ isFilled }) => isFilled)).toBe(wave);
    // The lines to "Cross product", "Matrix" and "Determinant".
    expect(frames[wave]!.waves).toBe(3);
    const { reached } = frames[0]!;
    expect(frames.slice(0, open).every(item => item.reached === reached)).toBe(
      true
    );
    // The line from "Norm", and the two lines of the theme "Matrices".
    expect(frames[open]!.reached).toBe(reached + 3);
    expect(frames.at(-1)!.reached).toBe(reached + 6);

    await node(page, "Dot product").click();
    await page.getByRole("link", { name: "Practice again" }).click();
    await answer(page);
    await expect(
      page.getByRole("link", { name: "Next concept: Cross product" })
    ).toBeVisible();
    await record(page);
    await treeLink(page).click();
    await expect(page.getByRole("complementary")).toBeVisible();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(600);
    expect((await recorded(page)).some(({ fills }) => fills)).toBe(false);
  });

  test("the dots of a line stay at their place", async ({ page }) => {
    await mockTree(page);
    await page.goto(EXERCISES);
    await answer(page);
    await record(page);
    await treeLink(page).click();
    await expect(filling(page)).toBeVisible();
    await expect(filling(page)).toBeHidden();
    const dots = (await recorded(page)).flatMap(frame => frame.dots);
    expect(dots.length).toBeGreaterThan(100);
    expect(new Set(dots.map(({ period }) => period))).toEqual(new Set([11]));
    expect(new Set(dots.map(({ center }) => center))).toEqual(new Set([1]));
    const line = page.locator("svg > .line-prerequisite").first();
    await expect(line).toHaveCSS("stroke-width", "4px");
  });

  test("without an earlier tree, the exercise page knows the tree before the exercises", async ({
    page
  }) => {
    await mockTree(page);
    await page.goto(EXERCISES);
    await answer(page);
    await page.getByRole("link", { name: "Back to the skill tree" }).click();
    await expect(filling(page)).toBeVisible();
    await expect(page).toHaveURL("/subjects/1/tree");
    expect(await distance(page, "Dot product")).toBeLessThan(5);
  });

  test("Back to a tree with a different open concept shows the completion", async ({
    page
  }) => {
    await mockTree(page);
    await page.goto("/subjects/1/tree/2");
    await expect(node(page, "Dot product")).toBeVisible();
    await pageContent(page).evaluate(element => element.scrollTo(0, 0));
    await page.getByRole("link", { name: "Do the exercises" }).click();
    await answer(page);
    await page.goBack();
    await expect(filling(page)).toBeVisible();
    await expect(page).toHaveURL("/subjects/1/tree");
    await expect(page.getByRole("complementary")).toBeHidden();
    expect(await distance(page, "Dot product")).toBeLessThan(5);
  });

  test("an action of the learner keeps the tree at its place", async ({
    page
  }) => {
    await mockTree(page);
    await page.goto(EXERCISES);
    await answer(page);
    await treeLink(page).click();
    await expect(filling(page)).toBeVisible();
    await page.mouse.move(640, 250);
    await page.mouse.wheel(0, -20);
    await expect(filling(page)).toBeHidden();
    const before = await contentScroll(page);
    await page.waitForTimeout(500);
    expect(await contentScroll(page)).toBe(before);
    await expect(node(page, "Dot product")).toHaveClass(/concept--filled/);
    await expect(node(page, "Matrix")).toHaveClass(/concept--available/);
  });

  test("an exercise that does not complete the concept opens the concept", async ({
    page
  }) => {
    await mockTree(page, { completes: false });
    await page.goto(EXERCISES);
    await answer(page);
    await expect(
      page.getByRole("link", { name: /^Next concept/ })
    ).toBeHidden();
    await record(page);
    await treeLink(page).click();
    await expect(page.getByRole("complementary")).toBeVisible();
    await expect(page).toHaveURL("/subjects/1/tree/2");
    await page.waitForTimeout(600);
    expect((await recorded(page)).some(({ fills }) => fills)).toBe(false);
  });

  test("the results propose the next concept only after the tree showed the completion", async ({
    page
  }) => {
    await mockTree(page);
    await page.goto(EXERCISES);
    await answer(page);
    const next = page.getByRole("link", { name: /^Next concept/ });
    const again = page.getByRole("button", { name: "Practice again" });
    await expect(treeLink(page)).toHaveClass(/bg-primary/);
    await expect(again).not.toHaveClass(/bg-primary/);
    await expect(next).toBeHidden();
    await again.click();
    await answer(page);
    await expect(treeLink(page)).toHaveClass(/bg-primary/);
    await expect(next).toBeHidden();
  });

  test("the tree shows the open concept again after another page", async ({
    page
  }) => {
    await mockTree(page);
    await page.goto("/subjects/1/tree/4");
    await expect.poll(() => distance(page, "Cross product")).toBeLessThan(5);
    await page.getByRole("link", { name: "Do the exercises" }).click();
    await page.getByRole("link", { name: "Back to the skill tree" }).click();
    await expect(page.getByRole("complementary")).toBeVisible();
    expect(await distance(page, "Cross product")).toBeLessThan(5);
  });
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 360, height: 640 }, hasTouch: true });

  const tab = (page: Page, name: RegExp) => page.getByRole("tab", { name });

  test("a small circle shows the unlock, then the tree goes to the other theme", async ({
    page
  }) => {
    await mockTree(page, { withChild: false });
    await page.goto(EXERCISES);
    await answer(page);
    await treeLink(page).tap();
    await expect(filling(page)).toBeVisible();
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(tab(page, /Vectors/)).toHaveAttribute("aria-selected", "true");
    const port = page.getByRole("button", { name: "Matrix. Opens" });
    await expect(port).toHaveClass(/concept--locked/);
    await expect(port).toHaveClass(/concept--unlocked/);

    await expect(tab(page, /Matrices/)).toHaveAttribute(
      "aria-selected",
      "true"
    );
    const matrix = node(page, "Matrix");
    await expect(matrix).toHaveClass(/concept--locked/);
    await expect(matrix).toHaveClass(/concept--unlocked/);
    await expect(matrix).toBeInViewport();
    await expect(page).toHaveURL("/subjects/1/tree?theme=2");
    await expect(page.getByRole("dialog")).toBeHidden();
  });

  test("a touch keeps the theme", async ({ page }) => {
    await mockTree(page, { withChild: false });
    await page.goto(EXERCISES);
    await answer(page);
    await treeLink(page).tap();
    await expect(filling(page)).toBeVisible();
    await page.touchscreen.tap(340, 300);
    await expect(filling(page)).toBeHidden();
    await page.waitForTimeout(300);
    await expect(tab(page, /Vectors/)).toHaveAttribute("aria-selected", "true");
    await expect(
      page.getByRole("button", { name: "Matrix. Opens" })
    ).toHaveClass(/concept--available/);
  });

  test("with reduced motion, the tree opens at the next concept", async ({
    page
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await mockTree(page, { withChild: false });
    await page.goto(EXERCISES);
    await answer(page);
    await record(page);
    await treeLink(page).tap();
    await expect(tab(page, /Matrices/)).toHaveAttribute(
      "aria-selected",
      "true"
    );
    await expect(node(page, "Matrix")).toHaveClass(/concept--available/);
    await expect(node(page, "Matrix")).toBeInViewport();
    await expect(page).toHaveURL("/subjects/1/tree?theme=2");
    expect(
      (await recorded(page)).some(({ fills, waves }) => fills || waves)
    ).toBe(false);
  });
});
