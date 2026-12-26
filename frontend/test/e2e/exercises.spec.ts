import { expect, test, type Locator, type Page } from "@playwright/test";

import { contentScroll, documentRange, scrollToEnd } from "./fixed-page";
import { mockApi } from "./mock-api";

const concept = (id: number, title: string, parent_ids: number[]) => ({
  id,
  theme_id: 1,
  title,
  description: "",
  from_sources: true,
  parent_ids,
  prerequisite_ids: [],
  exercises: 2,
  exercises_passed: 0,
  completed: false
});

const seen = { variant: 0, attempts: 0 };
const choiceQuestion = {
  id: 11,
  ...seen,
  difficulty: 1,
  answer_type: "multiple_choice",
  text: "Which maps are linear?",
  choices: ["A rotation", "A translation", "A reflection"],
  passed: false,
  last_attempt_at: null
};
const openQuestion = {
  id: 12,
  ...seen,
  difficulty: 3,
  answer_type: "open",
  text: "Give the matrix of the identity map.",
  choices: [],
  passed: false,
  last_attempt_at: null
};

const references = [
  {
    source_id: 1,
    source_title: "Lecture notes",
    source_part_id: 1,
    page_number: 3,
    boxes: []
  }
];
const choiceSolution = {
  answer_type: "multiple_choice",
  text: choiceQuestion.text,
  choices: choiceQuestion.choices.map((text, index) => ({
    text,
    correct: index !== 1,
    explanation: index === 1 ? "It moves the origin." : null
  }))
};
const openSolution = {
  answer_type: "open",
  text: openQuestion.text,
  reference_answer: "The diagonal has ones."
};

interface Attempt {
  selected_choices?: number[];
  text?: string | null;
  drawing?: string | null;
  dont_know: boolean;
  confidence: number;
}

/** Scores open answers with the given scores, and keeps the attempts. */
async function openPage(
  page: Page,
  exercises: object[],
  openScores: number[] = [],
  { path = "exercises", toStrengthen = [] as number[] } = {}
) {
  const attempts: Attempt[] = [];
  await mockApi(page, {
    "GET /api/concepts/5/exercises": exercises,
    "GET /api/subjects/2/tree": route =>
      route.fulfill({
        json: {
          themes: [{ id: 1, title: "Matrices" }],
          to_strengthen: toStrengthen,
          concepts: [
            concept(4, "Vector", []),
            { ...concept(5, "Linear map", [4]), completed: attempts.length > 0 }
          ]
        }
      }),
    "GET /api/sources/1/pages/3": { pages: 9, text_boxes: [], pictures: [] },
    "POST /api/exercises/11/attempts": route => {
      const attempt: Attempt = route.request().postDataJSON();
      attempts.push(attempt);
      const correct = attempt.selected_choices?.toSorted().join() === "0,2";
      return route.fulfill({
        status: 201,
        json: {
          score: correct ? 1 : 0,
          feedback: null,
          solution: choiceSolution,
          references
        }
      });
    },
    "POST /api/exercises/12/attempts": route => {
      const attempt: Attempt = route.request().postDataJSON();
      attempts.push(attempt);
      return route.fulfill({
        status: 201,
        json: {
          score: attempt.dont_know ? 0 : (openScores.shift() ?? 1),
          feedback: attempt.dont_know ? null : "I read **your** answer.",
          solution: openSolution,
          references
        }
      });
    }
  });
  await page.goto(`/subjects/2/concepts/5/${path}`);
  return attempts;
}

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });

async function draw(page: Page, pad: Locator, points: [number, number][]) {
  const box = (await pad.boundingBox())!;
  const at = ([x, y]: [number, number]) =>
    [box.x + x * box.width, box.y + y * box.height] as const;
  await page.mouse.move(...at(points[0]!));
  await page.mouse.down();
  for (const point of points.slice(1)) {
    await page.mouse.move(...at(point), { steps: 5 });
  }
  await page.mouse.up();
}

test("a wrong exercise comes back at the end, then the results show", async ({
  page
}) => {
  const attempts = await openPage(page, [choiceQuestion, openQuestion]);
  await expect(page.getByText("It is easier to learn first")).toContainText(
    "Vector"
  );
  await expect(button(page, "Check the answer")).toBeDisabled();

  await page.getByRole("checkbox", { name: "A translation" }).focus();
  await page.keyboard.press("Space");
  const slider = page.getByRole("slider", { name: "How sure are you?" });
  await slider.press("ArrowLeft");
  await expect(slider).toHaveAttribute("aria-valuetext", "90%");
  await button(page, "Check the answer").click();
  await expect(
    page.getByText("You were 90% sure, but your answer is not correct.")
  ).toBeVisible();
  await expect(page.getByText("It moves the origin.")).toBeVisible();
  await expect(page.getByText(/^Correct answer/)).toHaveCount(2);
  await expect(button(page, "Next exercise")).toBeFocused();

  await page.getByText("Lecture notes").click();
  await expect(page.getByRole("dialog")).toContainText("Page 3 of 9");
  await page.keyboard.press("Escape");

  await button(page, "Next exercise").click();
  await expect(
    page.getByRole("heading", { name: "Give the matrix" })
  ).toBeFocused();
  await page.getByLabel("Your answer").fill("Ones on the diagonal");
  await button(page, "Check the answer").click();
  await expect(page.getByText("I read your answer.")).toBeVisible();
  await expect(page.getByText("The diagonal has ones.")).toBeVisible();
  await expect(page.getByText("Ones on the diagonal")).toBeVisible();
  await expect(page.getByText("Lecture notes")).toBeHidden();
  await button(page, 'Expand "References"').click();
  await expect(page.getByText("Lecture notes")).toBeVisible();

  await button(page, "Next exercise").click();
  await expect(page.getByText("Exercise 1 of 2, new try")).toBeVisible();
  await expect(page.getByRole("checkbox", { checked: true })).toHaveCount(0);
  await page.getByRole("checkbox", { name: "A rotation" }).click();
  await page.getByRole("checkbox", { name: "A reflection" }).click();
  await button(page, "Check the answer").click();
  await button(page, "Show the results").click();

  await expect(
    page.getByRole("heading", { name: "2 of 2 answers are correct" })
  ).toBeFocused();
  await expect(
    page.getByText("Score of your first answers: 50%")
  ).toBeVisible();
  await expect(page.getByText("after 2 tries")).toHaveCount(1);
  await expect(page.getByText("You completed the concept")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Skill tree", exact: true })
  ).toBeVisible();
  await expect(page.getByRole("link", { name: /^Next concept/ })).toBeHidden();
  expect(attempts).toEqual([
    { ...seen, selected_choices: [1], dont_know: false, confidence: 0.9 },
    expect.objectContaining({ text: "Ones on the diagonal", drawing: null }),
    { ...seen, selected_choices: [0, 2], dont_know: false, confidence: 1 }
  ]);

  await button(page, "Practice again").click();
  await expect(page.getByText("Exercise 1 of 2")).toBeVisible();
});

test("a session to strengthen a concept has two exercises and proposes the next one", async ({
  page
}) => {
  const done = (day: number) => ({
    passed: true,
    last_attempt_at: `2026-03-0${day}T10:00:00Z`
  });
  const exercises = [
    { ...choiceQuestion, ...done(1) },
    { ...choiceQuestion, id: 13, ...done(2) },
    { ...openQuestion, ...done(3) }
  ];
  await openPage(page, exercises, [0.5], {
    path: "strengthen",
    toStrengthen: [5, 4]
  });
  await expect(page.getByText("Exercise 1 of 2")).toBeVisible();
  await button(page, "I don’t know").click();
  await button(page, "Next exercise").click();
  await expect(page.getByText(openQuestion.text)).toBeVisible();
  await button(page, "I don’t know").click();
  await button(page, "Next exercise").click();
  await expect(page.getByText("Exercise 1 of 2, new try")).toBeVisible();
  await button(page, "Finish").click();

  await expect(page.getByText("stays completed")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Open the lesson" })
  ).toHaveAttribute("href", "/subjects/2/concepts/5/lesson");
  await page.getByRole("link", { name: "Strengthen: Vector" }).click();
  await expect(page).toHaveURL("/subjects/2/concepts/4/strengthen");
});

test("a drawing goes to the scorer as a dark WebP image, with the text", async ({
  page
}) => {
  await page.emulateMedia({ colorScheme: "dark" });
  const attempts = await openPage(page, [openQuestion], [0.5]);
  await page.getByLabel("Your answer").fill("See the drawing");
  await page.getByRole("tab", { name: "Drawing" }).click();
  await expect(page.getByRole("tab", { name: "Text" })).toHaveAccessibleName(
    "Text, with content"
  );

  const pad = page.getByRole("img", { name: "Your drawing" });
  const lines = pad.locator("path");
  await expect(button(page, "Undo")).toBeDisabled();
  await draw(page, pad, [
    [0.2, 0.2],
    [0.7, 0.8]
  ]);
  await draw(page, pad, [
    [0.7, 0.2],
    [0.2, 0.8]
  ]);
  await expect(lines).toHaveCount(2);
  const [box, line] = [
    await pad.boundingBox(),
    await lines.first().boundingBox()
  ];
  expect(line!.width).toBeGreaterThan(box!.width * 0.49);
  expect(line!.height).toBeGreaterThan(box!.height * 0.59);
  await button(page, "Undo").click();
  await expect(lines).toHaveCount(1);
  await button(page, "Clear").click();
  await expect(lines).toHaveCount(0);
  await draw(page, pad, [
    [0.2, 0.2],
    [0.7, 0.8]
  ]);
  await button(page, "Check the answer").click();

  await expect(page.getByText("Partly correct: 50%")).toBeVisible();
  await expect(page.getByText("See the drawing")).toBeVisible();
  await expect(lines).toHaveCount(1);

  expect(attempts[0]!.text).toBe("See the drawing");
  const webp = Buffer.from(attempts[0]!.drawing!, "base64");
  expect(webp.subarray(8, 12).toString()).toBe("WEBP");
  const { side, ...colors } = await page.evaluate(
    async bytes => {
      const image = await createImageBitmap(new Blob([new Uint8Array(bytes)]));
      const canvas = new OffscreenCanvas(image.width, image.height);
      const context = canvas.getContext("2d")!;
      context.drawImage(image, 0, 0);
      const { data } = context.getImageData(0, 0, image.width, image.height);
      const visible = new Set<number>();
      for (let i = 0; i < data.length; i += 4) {
        if (data[i + 3]) visible.add(data[i]!);
      }
      return {
        visible: [...visible],
        corner: data[3],
        side: Math.max(image.width, image.height)
      };
    },
    [...webp]
  );
  expect(colors).toEqual({ visible: [0], corner: 0 });
  expect(side).toBeLessThanOrEqual(1024);
});

const fullScreen = (page: Page) =>
  page.getByRole("dialog", { name: "Drawing" });

test("the full screen has a canvas without edges", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1280, height: 600 });
  await openPage(page, []);
  await page.goto("/subjects/2/tree");
  const attempts = await openPage(page, [openQuestion], [1]);
  const small = page.getByRole("img", { name: "Your drawing" });
  await page.getByRole("tab", { name: "Drawing" }).click();
  await draw(page, small, [
    [0.4, 0.4],
    [0.6, 0.6]
  ]);
  const smallBox = await small.locator("path").boundingBox();
  const scroll = await contentScroll(page);
  const entries = await page.evaluate(() => history.length);
  await button(page, "Full screen").press("Enter");

  const screen = fullScreen(page);
  const canvas = screen.getByRole("img", { name: "Your drawing" });
  const lines = canvas.locator("path");
  const box = (await canvas.boundingBox())!;
  const layer = (await screen.boundingBox())!;
  expect(layer).toEqual({ x: 0, y: 0, width: 1280, height: 600 });
  const center = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  /** The center of a line, from the center of the canvas. */
  const place = async (index = 0) => {
    const line = (await lines.nth(index).boundingBox())!;
    return {
      x: Math.round(line.x + line.width / 2 - center.x),
      y: Math.round(line.y + line.height / 2 - center.y),
      width: Math.round(line.width)
    };
  };
  const width = Math.round(smallBox!.width);
  await expect.poll(place).toEqual({ x: 0, y: 0, width });

  await test.step("the right button and the wheel pan", async () => {
    await page.mouse.move(center.x, center.y);
    await page.mouse.down({ button: "right" });
    await page.mouse.move(center.x - 500, center.y - 100, { steps: 4 });
    await page.mouse.up({ button: "right" });
    expect(await place()).toEqual({ x: -500, y: -100, width });
    await page.mouse.wheel(300, 700);
    await expect.poll(place).toEqual({ x: -800, y: -800, width });
    await draw(page, canvas, [
      [0.5, 0.5],
      [0.7, 0.8]
    ]);
    await expect(lines).toHaveCount(2);
    expect((await place(1)).x).toBeGreaterThan(0);
  });

  await test.step("Ctrl and the wheel zoom at the pointer", async () => {
    const before = await place(1);
    await page.mouse.move(center.x, center.y);
    await page.keyboard.down("Control");
    await page.mouse.wheel(0, -10);
    await expect
      .poll(async () => (await place(1)).width / before.width)
      .toBeCloseTo(Math.exp(0.1), 1);
    for (let i = 0; i < 12; i++) await page.mouse.wheel(0, 100);
    await page.keyboard.up("Control");
    await expect
      .poll(async () => (await place(1)).width / before.width)
      .toBeCloseTo(0.1, 1);
    await screen.getByRole("button", { name: "Show all" }).click();
    await expect
      .poll(async () => {
        const [first, second] = [await place(), await place(1)];
        return [first.x + second.x < 5, first.x < 0, second.x > 0];
      })
      .toEqual([true, true, true]);
  });

  await test.step("Ctrl+Z removes a line, and the question opens", async () => {
    await draw(page, canvas, [
      [0.1, 0.1],
      [0.2, 0.2]
    ]);
    await expect(lines).toHaveCount(3);
    await page.keyboard.press("Control+z");
    await expect(lines).toHaveCount(2);
    const toggle = screen.getByRole("button", { name: "Question" });
    const text = screen.getByText(openQuestion.text);
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(text).toBeHidden();
    await toggle.press("Enter");
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(text).toBeVisible();
  });

  await test.step("Escape and Back close the layer", async () => {
    await page.keyboard.press("Escape");
    await expect(screen).toHaveCount(0);
    await expect(button(page, "Full screen")).toBeFocused();
    const [pad, first, second] = [
      (await small.boundingBox())!,
      (await small.locator("path").first().boundingBox())!,
      (await small.locator("path").last().boundingBox())!
    ];
    expect(first.x).toBeGreaterThan(pad.x);
    expect(first.y).toBeGreaterThan(pad.y);
    expect(second.x + second.width).toBeLessThan(pad.x + pad.width);
    expect(second.y + second.height).toBeLessThan(pad.y + pad.height);
    await draw(page, small, [
      [0.1, 0.8],
      [0.2, 0.9]
    ]);
    await expect(small.locator("path")).toHaveCount(3);

    await button(page, "Full screen").click();
    await expect(lines).toHaveCount(3);
    await page.goBack();
    await expect(screen).toHaveCount(0);
    await expect(small.locator("path")).toHaveCount(3);
    expect(await contentScroll(page)).toBe(scroll);
    expect(await page.evaluate(() => history.length)).toBe(entries + 1);
  });

  await button(page, "Check the answer").click();
  await expect(page.getByText("Correct", { exact: true })).toBeVisible();
  const webp = Buffer.from(attempts[0]!.drawing!, "base64");
  const { width: imageWidth, height } = await page.evaluate(
    async bytes => {
      const image = await createImageBitmap(new Blob([new Uint8Array(bytes)]));
      return { width: image.width, height: image.height };
    },
    [...webp]
  );
  expect(imageWidth).toBeGreaterThan(1024);
  expect(imageWidth).toBeLessThanOrEqual(2048);
  expect(height).toBeGreaterThan(700);

  // One step back leaves the exercise.
  await page.goBack();
  await expect(page).toHaveURL("/subjects/2/tree");
});

test("a browser that cannot write WebP sends the drawing as PNG", async ({
  page
}) => {
  await page.addInitScript(() => {
    const { toDataURL } = HTMLCanvasElement.prototype;
    HTMLCanvasElement.prototype.toDataURL = function () {
      return toDataURL.call(this, "image/png");
    };
  });
  const attempts = await openPage(page, [openQuestion], [1]);
  await page.getByRole("tab", { name: "Drawing" }).click();
  await draw(page, page.getByRole("img", { name: "Your drawing" }), [
    [0.2, 0.2],
    [0.7, 0.8]
  ]);
  await button(page, "Check the answer").click();
  await expect(page.getByText("Correct", { exact: true })).toBeVisible();
  const png = Buffer.from(attempts[0]!.drawing!, "base64");
  expect(png.subarray(1, 4).toString()).toBe("PNG");
});

test("one pointer draws, and a pen replaces the palm", async ({ page }) => {
  await openPage(page, [openQuestion]);
  await page.getByRole("tab", { name: "Drawing" }).click();
  const pad = page.getByRole("img", { name: "Your drawing" });
  /** Finds the pad again for each event, because the page can move. */
  const send = (
    type: string,
    pointerId: number,
    pointerType: string,
    x: number
  ) =>
    pad.evaluate(
      (element, { type, x, ...options }) => {
        const { left, top } = element.getBoundingClientRect();
        const position = { clientX: left + x, clientY: top + x };
        element.dispatchEvent(
          new PointerEvent(type, { ...options, ...position, bubbles: true })
        );
      },
      { type, pointerId, pointerType, x }
    );
  // The browser captures only real pointers.
  await page.evaluate(() => {
    Element.prototype.setPointerCapture = () => {};
  });
  const lines = pad.locator("path");

  await send("pointerdown", 1, "touch", 20);
  await send("pointerdown", 2, "touch", 90);
  await send("pointermove", 2, "touch", 120);
  await send("pointerup", 2, "touch", 120);
  await expect(lines).toHaveCount(0);
  await send("pointermove", 1, "touch", 60);
  await send("pointerup", 1, "touch", 60);
  await expect(lines).toHaveCount(1);

  await send("pointerdown", 3, "touch", 20);
  await send("pointerdown", 4, "pen", 30);
  await send("pointermove", 4, "pen", 70);
  await send("pointerup", 3, "touch", 20);
  await send("pointerup", 4, "pen", 70);
  await send("pointerdown", 5, "touch", 20);
  await send("pointerup", 5, "touch", 20);
  await expect(lines).toHaveCount(2);
  await expect(lines.last()).toHaveAttribute("d", /^M30\.0 30\.0/);
});

test("the solution shows without an answer, and the learner can stop", async ({
  page
}) => {
  const attempts = await openPage(page, [openQuestion, choiceQuestion]);
  await button(page, "I don’t know").click();
  await expect(page.getByText("Here is the solution")).toBeVisible();
  await expect(page.getByText("The diagonal has ones.")).toBeVisible();
  expect(attempts[0]!.dont_know).toBe(true);

  await button(page, "Finish").click();
  await expect(
    page.getByRole("heading", { name: "0 of 2 answers are correct" })
  ).toBeVisible();
  await expect(page.getByText("Not correct yet")).toBeVisible();
  await expect(page.getByText("Not done")).toBeVisible();
});

test("the answer stays after an error, and the learner sends it one time", async ({
  page
}) => {
  await openPage(page, [openQuestion]);
  let calls = 0;
  let answer = () => {};
  await page.route("**/api/exercises/12/attempts", async route => {
    calls++;
    await new Promise<void>(resolve => (answer = resolve));
    await route.fulfill({
      status: 503,
      json: { detail: "The LLM service did not answer." }
    });
  });
  await page.getByLabel("Your answer").fill("Ones on the diagonal");
  await button(page, "Check the answer").dblclick();
  await expect(page.getByRole("status")).toContainText(
    "The model reads your answer"
  );
  await expect.poll(() => calls).toBe(1);
  answer();
  await expect(page.getByRole("alert")).toContainText(
    "The LLM service did not answer."
  );
  expect(calls).toBe(1);
  await expect(page.getByLabel("Your answer")).toHaveValue(
    "Ones on the diagonal"
  );

  await page.unroute("**/api/exercises/12/attempts");
  await button(page, "Check the answer").click();
  await expect(page.getByText("You were 100% sure")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a double click on the check does not skip the feedback", async ({
  page
}) => {
  await openPage(page, [choiceQuestion, openQuestion]);
  await page.getByRole("checkbox").first().click();
  await button(page, "Check the answer").dblclick({ delay: 60 });
  await expect(button(page, "Next exercise")).toBeVisible();
  await page.waitForTimeout(300);
  await expect(page.getByText("You were 100% sure")).toBeVisible();
});

test("the page asks before an answer without a check is lost", async ({
  page
}) => {
  await openPage(page, [openQuestion]);
  await page.getByLabel("Your answer").fill("Ones");
  const back = page.getByRole("link", { name: "Back to the skill tree" });
  await back.click();
  await button(page, "Stay").click();
  await expect(page.getByLabel("Your answer")).toHaveValue("Ones");

  await back.click();
  // The first dialog can still be on its way out.
  await button(page, "Leave").last().click();
  await expect(page).toHaveURL("/subjects/2/tree/5");
});

for (const { choice, path } of [
  { choice: "Stay", path: "/subjects/2/concepts/5/exercises" },
  { choice: "Leave", path: "/subjects/2/tree" }
]) {
  test(`one question shows for two steps back, then ${choice}`, async ({
    page
  }) => {
    await openPage(page, [openQuestion]);
    await page.goto("/subjects/2/tree");
    await page.getByRole("button", { name: /^Linear map/ }).click();
    await page.getByRole("link", { name: "Do the exercises" }).click();
    const field = page.getByLabel("Your answer");
    await field.fill("Ones");
    await page.goBack();
    await expect(page.getByRole("dialog")).toHaveCount(1);
    await page.goBack();
    await page.waitForTimeout(300);
    await expect(page.getByRole("dialog")).toHaveCount(1);
    await button(page, choice).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page).toHaveURL(path);
    if (choice === "Stay") {
      await expect(field).toHaveValue("Ones");
      await page.goBack();
      await expect(page.getByRole("dialog")).toHaveCount(1);
    }
  });
}

test("the learner can leave during the check, and a failure has a message", async ({
  page
}) => {
  await openPage(page, [openQuestion]);
  let answer = () => {};
  await page.route("**/api/exercises/12/attempts", async route => {
    await new Promise<void>(resolve => (answer = resolve));
    await route.fulfill({ status: 503, json: { detail: "No LLM." } });
  });
  await page.getByLabel("Your answer").fill("Ones");
  await button(page, "Check the answer").click();
  await expect(page.getByText("The model reads your answer")).toBeVisible();
  await page.getByRole("link", { name: "Back to the skill tree" }).click();
  await expect(page).toHaveURL("/subjects/2/tree/5");
  await expect(page.getByText("Leave this answer?")).toBeHidden();
  answer();
  await expect(page.locator(".q-notification")).toContainText(
    "The app did not check your answer. A service is not available."
  );
});

test("a concept without exercises has a way back", async ({ page }) => {
  await openPage(page, []);
  await expect(
    page.getByText("This concept has no exercises yet")
  ).toBeVisible();
});

test("a reported exercise leaves the session until its correction is ready", async ({
  page
}) => {
  const lists = { exercises: [choiceQuestion, openQuestion] as object[] };
  await openPage(page, lists.exercises);
  await page.route("**/api/concepts/5/exercises", route =>
    route.fulfill({ json: lists.exercises })
  );
  const reports: object[] = [];
  await page.route("**/api/exercises/*/report", route => {
    reports.push(route.request().postDataJSON());
    const id = Number(route.request().url().split("/").at(-2));
    lists.exercises = lists.exercises.map(item =>
      "id" in item && item.id === id ? { ...item, correcting: true } : item
    );
    return route.fulfill({ status: 202, json: null });
  });
  const question = page.getByRole("heading", { level: 2 }).first();

  // From the feedback, with a text
  await page.getByRole("checkbox", { name: "A translation" }).click();
  await button(page, "Check the answer").click();
  await button(page, "Report an error").click();
  await page.getByLabel("What is wrong?").fill("A translation is linear.");
  await button(page, "Send the report").click();
  await expect(question).toContainText("Give the matrix");
  await expect(question).toBeFocused();
  await expect(page.getByText("Exercise 1 of 1")).toBeVisible();

  // Before the answer, without a text
  await button(page, "Report an error").click();
  // The first dialog can still be on its way out.
  await button(page, "Send the report").last().click();
  await expect(question).toHaveText("The model examines your report");
  expect(reports).toEqual([
    { variant: 0, text: "A translation is linear." },
    { variant: 0, text: "" }
  ]);

  const corrected = {
    ...choiceQuestion,
    variant: 1,
    text: "Which are linear?"
  };
  lists.exercises = [{ ...openQuestion, correcting: true }, corrected];
  await expect(
    page.getByText("The corrected exercise is ready.")
  ).toBeVisible();
  await expect(question).toHaveText("Which are linear?");

  lists.exercises = [
    { ...openQuestion, correction_error: "The LLM did not answer." },
    corrected
  ];
  await expect(
    page.getByText("The model did not correct the exercise.")
  ).toBeVisible();
  await expect(page.getByText("Exercise 1 of 2")).toBeVisible();
});

test("a failed exercise comes back with a new question, or with the same one if no new one is ready", async ({
  page
}) => {
  const texts = ["Which maps are linear?", "Which maps have an inverse?"];
  let present: object = { ...choiceQuestion, text: texts[0] };
  const attempts = await openPage(page, [present]);
  await page.route("**/api/concepts/5/exercises", route =>
    route.fulfill({ json: [present] })
  );
  const question = page.getByRole("heading", { level: 2 }).first();

  await button(page, "I don’t know").click();
  present = { ...present, attempts: 1 };
  await button(page, "Try again").click();
  await expect(page.getByText("new try")).toBeVisible();
  await expect(question).toHaveText(texts[0]!);
  await expect(question).toBeFocused();

  await button(page, "I don’t know").click();
  present = { ...present, text: texts[1], variant: 1, attempts: 2 };
  await expect(button(page, "Try again")).toBeVisible();
  await expect(question).toHaveText(texts[0]!);
  await button(page, "Try again").click();
  await expect(question).toHaveText(texts[1]!);

  await page.getByRole("checkbox", { name: "A rotation" }).click();
  await page.getByRole("checkbox", { name: "A reflection" }).click();
  await button(page, "Check the answer").click();
  present = { ...present, text: "Not seen", variant: 2, attempts: 3 };
  await button(page, "Show the results").click();
  await expect(page.getByText(texts[1]!)).toBeVisible();
  await expect(page.getByText("Not seen")).toHaveCount(0);
  expect(attempts).toMatchObject([
    { variant: 0, attempts: 0 },
    { variant: 0, attempts: 1 },
    { variant: 1, attempts: 2 }
  ]);
});

test("the page shows the present question if the answered one is too old", async ({
  page
}) => {
  await openPage(page, [choiceQuestion]);
  await page.route("**/api/exercises/11/attempts", route =>
    route.fulfill({ status: 409, json: { detail: "The exercise changed." } })
  );
  const present = { ...choiceQuestion, variant: 3, text: "Which are linear?" };
  await page.route("**/api/concepts/5/exercises", route =>
    route.fulfill({ json: [present] })
  );
  await page.getByRole("checkbox").first().click();
  await button(page, "Check the answer").click();
  await expect(page.getByText("The exercise changed.")).toBeVisible();
  const question = page.getByRole("heading", { level: 2 }).first();
  await expect(question).toHaveText("Which are linear?");
  await expect(page.getByRole("checkbox", { checked: true })).toHaveCount(0);

  await page.unroute("**/api/exercises/11/attempts");
  await button(page, "I don’t know").click();
  await expect(page.getByText("Here is the solution")).toBeVisible();
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 360, height: 740 } });

  test("the keyboard hides neither the field nor the button", async ({
    page
  }) => {
    await openPage(page, [openQuestion]);
    const field = page.getByLabel("Your answer");
    await field.fill("Ones");
    await page.setViewportSize({ width: 360, height: 430 });
    await expect(button(page, "Check the answer")).toBeInViewport({ ratio: 1 });
    const footer = page.locator(".q-footer");
    await expect
      .poll(async () => {
        const top = (await footer.boundingBox())!.y;
        return top - (await field.boundingBox())!.y;
      })
      .toBeGreaterThan(48);
  });

  test("the field stays above a keyboard that does not resize the page", async ({
    page
  }) => {
    await openPage(page, [
      { ...openQuestion, text: "A long question.\n\n".repeat(20) }
    ]);
    const field = page.getByLabel("Your answer");
    await field.focus();
    await page.evaluate(() => {
      const viewport = window.visualViewport!;
      const height = viewport.height - 280;
      Object.defineProperty(viewport, "height", { value: height });
      viewport.dispatchEvent(new Event("resize"));
    });
    const footer = page.locator(".q-footer");
    await expect
      .poll(async () => {
        const { y, height } = (await field.boundingBox())!;
        return (await footer.boundingBox())!.y - y - height;
      })
      .toBeGreaterThanOrEqual(0);
    await expect(field).toBeInViewport({ ratio: 1 });
  });

  for (const [name, height] of [
    ["Text", 360],
    ["Drawing", 360],
    ["Text", 700]
  ] as const) {
    test(`the page ends with the footer, ${name} at ${height} px`, async ({
      page
    }) => {
      // One tab opens at this height. The other one changes to it.
      if (name === "Text") await page.setViewportSize({ width: 360, height });
      await openPage(page, [openQuestion]);
      await page.getByRole("tab", { name }).click();
      await page.setViewportSize({ width: 360, height });
      const last =
        name === "Text" ? page.getByLabel("Your answer") : button(page, "Undo");
      const footer = page.locator(".q-footer");
      await expect
        .poll(async () => {
          await scrollToEnd(page);
          const { y, height: size } = (await footer.boundingBox())!;
          const content = (await last.boundingBox())!;
          return {
            below: Math.abs(Math.round(height - y - size)),
            covered: content.y + content.height > y,
            range: await documentRange(page)
          };
        })
        .toEqual({ below: 0, covered: false, range: 0 });
    });
  }

  test("the drawing area is in view and keeps its lines after a rotation", async ({
    page
  }) => {
    await openPage(page, [openQuestion]);
    await page.getByRole("tab", { name: "Drawing" }).click();
    await expect(button(page, "Undo")).toBeInViewport({ ratio: 1 });
    const pad = page.getByRole("img", { name: "Your drawing" });
    await draw(page, pad, [
      [0.5, 0.5],
      [0.9, 0.95]
    ]);
    const line = pad.locator("path");
    const path = await line.getAttribute("d");
    await page.setViewportSize({ width: 740, height: 360 });
    await expect(line).toHaveAttribute("d", path!);
    const inside = async () => {
      const [outer, inner] = [
        await pad.boundingBox(),
        await line.boundingBox()
      ];
      return (
        inner!.y + inner!.height <= outer!.y + outer!.height &&
        inner!.x + inner!.width <= outer!.x + outer!.width
      );
    };
    await expect.poll(inside).toBe(true);
  });
});

const calculation = {
  id: 14,
  ...seen,
  difficulty: 2,
  answer_type: "calculation",
  text: "Expand $\\omega(\\omega + 1)$.",
  choices: [],
  unit: "$\\mathrm{m^2}$",
  symbols: [{ name: "omega", latex: "\\omega" }],
  passed: false,
  last_attempt_at: null
};
const latex: Record<string, string> = {
  "omega^2": "\\omega^{2}",
  "omega^2+omega": "\\omega^{2} + \\omega"
};

/** The keys are the texts that the app can read. The preview of a text can wait. */
async function openCalculation(
  page: Page,
  {
    readings = [] as string[],
    gates = {} as Record<string, Promise<void>>
  } = {}
) {
  const attempts: Attempt[] = [];
  const drawings: string[] = [];
  const problem = "A parenthesis is not closed.";
  await mockApi(page, {
    "GET /api/concepts/5/exercises": [calculation],
    "GET /api/subjects/2/tree": {
      themes: [{ id: 1, title: "Matrices" }],
      to_strengthen: [],
      concepts: [concept(5, "Linear map", [])]
    },
    "POST /api/exercises/14/preview": async route => {
      const { text } = route.request().postDataJSON();
      await gates[text];
      return route.fulfill({
        json: latex[text]
          ? { latex: latex[text], problem: null }
          : { latex: null, problem }
      });
    },
    "POST /api/exercises/14/reading": route => {
      drawings.push(route.request().postDataJSON().drawing);
      const text = readings.shift();
      return text
        ? route.fulfill({ json: { text } })
        : route.fulfill({
            status: 422,
            json: { detail: "The model cannot read the drawing." }
          });
    },
    "POST /api/exercises/14/attempts": route => {
      const attempt: Attempt = route.request().postDataJSON();
      if (attempt.text && !latex[attempt.text]) {
        return route.fulfill({ status: 422, json: { detail: problem } });
      }
      attempts.push(attempt);
      return route.fulfill({
        status: 201,
        json: {
          score: attempt.text === "omega^2+omega" ? 1 : 0,
          feedback: null,
          solution: {
            answer_type: "calculation",
            text: calculation.text,
            solution: "omega^2 + omega",
            solution_latex: latex["omega^2+omega"],
            tolerance: 0,
            unit: calculation.unit,
            symbols: ["omega"],
            form: "expanded",
            explanation: "Multiply each term."
          },
          references
        }
      });
    }
  });
  await page.goto("/subjects/2/concepts/5/exercises");
  return { attempts, drawings };
}

const line: [number, number][] = [
  [0.2, 0.2],
  [0.7, 0.8]
];

test("a typed formula has a preview, and an unreadable text is not an attempt", async ({
  page
}) => {
  let release = () => {};
  const gate = new Promise<void>(resolve => (release = resolve));
  const { attempts } = await openCalculation(page, {
    gates: { "omega^2": gate }
  });
  const field = page.getByRole("textbox", { name: "Your answer" });
  await expect(field).toHaveAttribute("autocapitalize", "off");
  await expect(field).toHaveAccessibleDescription(/^m.*type omega/);
  await expect(button(page, "Check the answer")).toBeDisabled();
  const preview = page.getByRole("status").filter({ hasText: "app" });
  const height = (await preview.boundingBox())!.height;

  await field.fill("omega^(2");
  const message = page.getByText("A parenthesis is not closed.");
  await expect(message).toHaveCount(1);
  await expect(field).toHaveAttribute("aria-invalid", "true");
  await button(page, "Check the answer").click();
  await expect(page.getByRole("alert")).toContainText("parenthesis");
  expect(attempts).toEqual([]);

  // The response to the older text comes last.
  const old = page.waitForRequest(request =>
    (request.postData() ?? "").includes('"omega^2"')
  );
  await field.fill("omega^2");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await old;
  await field.fill("omega^2+omega");
  const formula = page.locator(".preview math");
  await expect(formula).toContainText("+");
  const late = page.waitForResponse(response =>
    (response.request().postData() ?? "").includes('"omega^2"')
  );
  release();
  await late;
  await expect(formula).toContainText("+");
  await expect(field).toHaveAttribute("aria-invalid", "false");
  expect((await page.locator(".preview").boundingBox())!.height).toBe(height);

  await button(page, "Check the answer").click();
  await expect(page.getByText("Correct", { exact: true })).toBeVisible();
  await expect(page.getByText("Multiply each term.")).toBeVisible();
  await expect(page.locator(".result--correct math")).toHaveCount(2);
  expect(attempts).toEqual([
    expect.objectContaining({ text: "omega^2+omega", drawing: null })
  ]);
});

test("the learner confirms or corrects what the model reads in a drawing", async ({
  page
}) => {
  const { attempts, drawings } = await openCalculation(page, {
    readings: ["", "omega^2", "omega^2"]
  });
  await page.getByRole("tab", { name: "Drawing" }).click();
  const field = page.getByRole("textbox", { name: "Your answer" });
  await expect(field).toHaveCount(0);
  const pad = page.getByRole("img", { name: "Your drawing" });
  await draw(page, pad, line);
  await expect(button(page, "Check the answer")).toBeDisabled();
  await button(page, "Read the drawing").click();
  await expect(page.getByRole("alert")).toContainText("cannot read");

  await button(page, "Read the drawing").click();
  await expect(field).toHaveValue("omega^2");
  await expect(page.locator(".preview math")).toBeVisible();
  // A changed drawing needs a new reading.
  await button(page, "Change the drawing").click();
  await expect(field).toHaveCount(0);
  await draw(page, pad, line);
  await expect(button(page, "Check the answer")).toBeDisabled();
  await button(page, "Read the drawing").click();
  await field.fill("omega^2+omega");
  await button(page, "Check the answer").click();
  await expect(page.getByText("Correct", { exact: true })).toBeVisible();
  expect(drawings).toHaveLength(3);
  expect(attempts).toEqual([
    expect.objectContaining({ text: "omega^2+omega", drawing: null })
  ]);

  // The last choice stays on the device.
  await page.reload();
  await expect(page.getByRole("tab", { name: "Drawing" })).toHaveAttribute(
    "aria-selected",
    "true"
  );
});

test("the full screen without a change keeps the text of a calculation", async ({
  page
}) => {
  await openCalculation(page);
  await page.getByRole("textbox", { name: "Your answer" }).fill("omega^2");
  await page.getByRole("tab", { name: "Drawing" }).click();
  await button(page, "Full screen").click();
  await page.keyboard.press("Control+z");
  await fullScreen(page)
    .getByRole("button", { name: "Close", exact: true })
    .click();
  await expect(fullScreen(page)).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Your answer" })).toHaveValue(
    "omega^2"
  );
});

test("a calculation without an answer shows the solution", async ({ page }) => {
  await openCalculation(page);
  await button(page, "I don’t know").click();
  await expect(page.getByText("Here is the solution")).toBeVisible();
  await expect(page.getByText("Multiply each term.")).toBeVisible();
  await expect(page.getByText("Your answer", { exact: true })).toHaveCount(0);
});

test.describe("on a touch screen", () => {
  test.use({
    hasTouch: true,
    isMobile: true,
    viewport: { width: 360, height: 740 }
  });

  test("the drawing area comes first, and the field has keys", async ({
    page
  }) => {
    await openCalculation(page);
    await expect(page.getByText("Draw your answer here")).toBeVisible();
    expect(await contentScroll(page)).toBe(0);
    await draw(page, page.getByRole("img", { name: "Your drawing" }), line);
    await button(page, "Read the drawing").tap();
    const problem = (await page.getByRole("alert").boundingBox())!;
    const footer = (await page.locator(".q-footer").boundingBox())!;
    expect(problem.y + problem.height).toBeLessThanOrEqual(footer.y);

    await page.getByRole("tab", { name: "Text" }).tap();
    const field = page.getByRole("textbox", { name: "Your answer" });
    await field.fill("2");
    await button(page, "Square root").tap();
    await expect(field).toHaveValue("2√(");
    await expect(field).toBeFocused();
  });

  test("two fingers move the full screen canvas and do not draw", async ({
    page
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await openCalculation(page);
    const small = page.getByRole("img", { name: "Your drawing" });
    await draw(page, small, line);
    const row = [
      (await button(page, "Undo").boundingBox())!,
      (await button(page, "Full screen").boundingBox())!
    ];
    expect(row[0]!.y).toBe(row[1]!.y);
    await button(page, "Full screen").tap();
    const canvas = fullScreen(page).getByRole("img", { name: "Your drawing" });
    const lines = canvas.locator("path");
    await expect(lines).toHaveCount(1);
    const path = await lines.first().getAttribute("d");
    const size = async () => (await lines.first().boundingBox())!.width;
    const width = await size();

    const client = await page.context().newCDPSession(page);
    const touch = (
      type: "touchStart" | "touchMove" | "touchEnd",
      ...points: [number, number][]
    ) =>
      client.send("Input.dispatchTouchEvent", {
        type,
        touchPoints: points.map(([x, y], id) => ({ x, y, id }))
      });
    await touch("touchStart", [150, 400]);
    await touch("touchMove", [150, 430]);
    await expect(canvas.locator("path")).toHaveCount(1);
    await touch("touchStart", [150, 430], [210, 430]);
    await touch("touchMove", [120, 430], [240, 430]);
    await expect.poll(async () => (await size()) / width).toBeCloseTo(2, 1);
    // The finger that stays does not draw.
    await touch("touchEnd", [120, 430]);
    await touch("touchMove", [120, 500]);
    await touch("touchEnd");
    await expect(lines).toHaveCount(1);
    await expect(lines).toHaveAttribute("d", path!);

    await touch("touchStart", [100, 300]);
    await touch("touchMove", [140, 340]);
    await touch("touchEnd");
    await expect(lines).toHaveCount(2);

    // After a pen, one finger is the palm, but two fingers still zoom.
    const pen = (
      type: "mousePressed" | "mouseMoved" | "mouseReleased",
      x = 0
    ) =>
      client.send("Input.dispatchMouseEvent", {
        type,
        x: 100 + x,
        y: 600,
        button: "left",
        buttons: 1,
        pointerType: "pen"
      });
    await pen("mousePressed");
    await pen("mouseMoved", 50);
    await pen("mouseReleased", 50);
    await expect(lines).toHaveCount(3);
    await touch("touchStart", [100, 300]);
    await touch("touchMove", [140, 340]);
    await touch("touchEnd");
    const before = await size();
    await touch("touchStart", [100, 300], [200, 300]);
    await touch("touchMove", [125, 300], [175, 300]);
    await touch("touchEnd");
    await expect.poll(async () => (await size()) / before).toBeCloseTo(0.5, 1);
    await expect(lines).toHaveCount(3);
  });
});
