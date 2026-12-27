import { expect, test, type Page } from "@playwright/test";

import { sampleTree } from "../sample-tree";

import {
  contentScroll,
  expectFixedPage,
  pageContent,
  scrollToEnd
} from "./fixed-page";
import { mockApi } from "./mock-api";

test.use({ viewport: { width: 360, height: 740 }, hasTouch: true });

const exercise = (id: number, text: string) => ({
  id,
  difficulty: 2,
  answer_type: "open",
  text,
  choices: [],
  variant: 0,
  attempts: 0,
  passed: false,
  last_attempt_at: null
});

const ingestion = {
  id: 7,
  subject_id: 1,
  source_id: 1,
  step: "review",
  error: null,
  pages: 24,
  pages_done: 24,
  pages_failed: 0,
  concepts: 0,
  concepts_ready: 0,
  concepts_failed: 0
};

const answers = {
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
  "GET /api/subjects/1/tree": sampleTree(60, 4),
  "GET /api/sources": Array.from({ length: 25 }, (_, index) => ({
    id: index + 1,
    title: `Document ${index + 1}`,
    kind: "document",
    media_type: "application/pdf",
    pages: 24,
    subject_ids: []
  })),
  "GET /api/ingestions": [ingestion],
  "GET /api/ingestions/7": {
    ...ingestion,
    failed_pages: [],
    draft: {
      themes: { nt1: "Matrices" },
      concepts: Object.fromEntries(
        Array.from({ length: 30 }, (_, index) => [
          `nc${index + 1}`,
          {
            title: `Matrix ${index + 1}`,
            description: "",
            theme: "nt1",
            from_sources: true,
            requires: index ? [`nc${index}`] : [],
            references: []
          }
        ])
      ),
      edits: {},
      exercises: [],
      last_key: 30,
      revised: false,
      written: []
    },
    approved: {}
  },
  "GET /api/concepts/1/exercises": [
    exercise(11, "A line of a long question.\n\n".repeat(30)),
    exercise(12, "A short question?")
  ],
  "POST /api/exercises/11/attempts": {
    score: 1,
    feedback: null,
    solution: { answer_type: "open", text: "", reference_answer: "" },
    references: []
  }
};

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });

/** Each page has long content, then an action makes it shorter. */
const pages: {
  name: string;
  path: string;
  open?: (page: Page) => Promise<void>;
  shorten: (page: Page) => Promise<void>;
}[] = [
  {
    name: "the exercises",
    path: "concepts/1/exercises",
    shorten: async page => {
      await page.getByLabel("Your answer").fill("Yes");
      await button(page, "Check the answer").tap();
      await expectFixedPage(page);
      await button(page, "Next exercise").tap();
      await expect(page.getByText("A short question?")).toBeInViewport();
      expect(await contentScroll(page)).toBe(0);
    }
  },
  {
    name: "the tree",
    path: "tree",
    shorten: async page => {
      await page.getByRole("tab", { name: "Matrices" }).tap();
      await expect(
        page.getByRole("heading", { name: "Matrices" })
      ).toBeInViewport();
    }
  },
  {
    name: "the ingestion",
    path: "ingestions/7",
    open: async page => {
      await page.getByRole("tab", { name: "Summary" }).tap();
      await button(page, 'Expand "New concepts"').tap();
      await expect(page.getByText("Matrix 30")).toBeVisible();
    },
    shorten: async page => {
      await button(page, 'Collapse "New concepts"').tap();
      await expect(page.getByText("Matrix 30")).toBeHidden();
      await expectFixedPage(page);
      await page.getByRole("tab", { name: "Tree" }).tap();
      await expect(page.getByRole("tab", { name: "Vectors" })).toBeVisible();
    }
  },
  {
    name: "the references",
    path: "references",
    shorten: async page => {
      await page.getByLabel("Find a document").fill("Document 7");
      await expect(page.getByText("Document 25")).toBeHidden();
    }
  }
];

for (const { name, path, open, shorten } of pages) {
  test(`only the content of ${name} scrolls, and the footer stays`, async ({
    page
  }) => {
    await mockApi(page, answers);
    await page.goto(`/subjects/1/${path}`);
    await expect(page.locator(".q-footer")).toBeVisible();
    await open?.(page);
    await expect
      .poll(async () => {
        await scrollToEnd(page);
        return contentScroll(page);
      })
      .toBeGreaterThan(100);
    await expectFixedPage(page);
    await shorten(page);
    await expectFixedPage(page);
  });
}

test("the keys scroll the content, and Back restores its position", async ({
  page
}) => {
  await mockApi(page, answers);
  await page.goto("/subjects/1/references");
  await expect(page.getByText("Document 25")).toBeVisible();
  await expect(pageContent(page)).toBeFocused();
  await page.keyboard.press("PageDown");
  await expect.poll(() => contentScroll(page)).toBeGreaterThan(300);
  const saved = () => page.evaluate(() => window.history.state.contentScroll);
  await expect
    .poll(async () => (await saved()) === (await contentScroll(page)))
    .toBe(true);
  const before = await contentScroll(page);
  await page.getByRole("link", { name: "Back to the subjects" }).tap();
  await expect(page).not.toHaveURL(/references/);
  await page.goBack();
  await expect.poll(() => contentScroll(page)).toBe(before);
});
