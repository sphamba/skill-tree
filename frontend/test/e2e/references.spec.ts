import { expect, test, type Page, type Route } from "@playwright/test";

import { mockApi } from "./mock-api";

const source = (id: number, title: string, subject_ids: number[] = []) => ({
  id,
  title,
  kind: "document",
  media_type: "application/pdf",
  pages: 12,
  subject_ids
});

const subjects = [
  {
    id: 1,
    title: "Linear algebra",
    description: "",
    language: "English",
    icon: null,
    source_ids: [1],
    themes: []
  }
];

const pdf = (name: string) => ({
  name,
  mimeType: "application/pdf",
  buffer: Buffer.from(name)
});

const answers = {
  "GET /api/subjects": subjects,
  "GET /api/sources": [
    source(1, "Lecture notes", [1]),
    source(2, "Problem set")
  ],
  "GET /api/ingestions": []
};

/** Counts the requests for the pages of source 2. Each picture has the size of a page. */
async function mockPages(page: Page, pages: number) {
  const requests: string[] = [];
  const paths = Array.from(
    { length: pages },
    (_, index) => `/api/sources/2/pages/${index + 1}`
  );
  await mockApi(page, {
    ...answers,
    ...Object.fromEntries(
      paths.flatMap((path, index) => [
        [
          `GET ${path}`,
          (route: Route) => {
            requests.push(path);
            return route.fulfill({
              json: {
                page_number: index + 1,
                pages,
                text: "",
                text_boxes: [],
                pictures: []
              }
            });
          }
        ],
        [
          `GET ${path}/image`,
          (route: Route) =>
            route.fulfill({
              contentType: "image/svg+xml",
              body: '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="800"/>'
            })
        ]
      ])
    )
  });
  return requests;
}

const openPages = (page: Page) =>
  page.getByRole("button", { name: "Show the pages of Problem set" }).click();

const upload = (page: Page, ...files: ReturnType<typeof pdf>[]) =>
  page.locator("input[type=file]").setInputFiles(files);

test("the uploads show each result, and the user can cancel one", async ({
  page
}) => {
  await mockApi(page, {
    ...answers,
    "POST /api/sources": (route: Route) => {
      const body = route.request().postData() ?? "";
      if (body.includes("copy.pdf")) {
        return route.fulfill({ status: 201, json: source(1, "Lecture notes") });
      }
      if (body.includes("new.pdf")) {
        return route.fulfill({ status: 201, json: source(3, "New notes") });
      }
      return undefined;
    }
  });
  await page.goto("/subjects/1/references");
  await upload(
    page,
    pdf("new.pdf"),
    pdf("copy.pdf"),
    pdf("slow.pdf"),
    pdf("summary.docx")
  );

  await expect(page.getByRole("radio", { name: "New notes" })).toBeVisible();
  await expect(
    page.getByText("already has this document: “Lecture notes”")
  ).toBeVisible();
  await expect(page.getByText("not a PDF, PNG, JPEG or WebP")).toBeVisible();
  const cancel = page.getByRole("button", {
    name: "Cancel the upload of slow.pdf"
  });
  await cancel.click();
  await expect(cancel).toBeHidden();
});

test("a dropped file goes to the library", async ({ page }) => {
  await mockApi(page, {
    ...answers,
    "POST /api/sources": source(3, "Dropped notes")
  });
  await page.goto("/subjects/1/references");
  const dataTransfer = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File(["x"], "notes.pdf", { type: "application/pdf" }));
    return data;
  });
  await page
    .getByText("Drop documents here")
    .dispatchEvent("dragenter", { dataTransfer });
  await page
    .getByText("Drop documents here")
    .dispatchEvent("dragover", { dataTransfer });
  await page
    .locator(".q-uploader__dnd")
    .dispatchEvent("drop", { dataTransfer });
  await expect(
    page.getByRole("radio", { name: "Dropped notes" })
  ).toBeChecked();
});

test("the user starts to read a document", async ({ page }) => {
  await mockApi(page, {
    ...answers,
    "POST /api/ingestions": (route: Route) => {
      expect(route.request().postDataJSON()).toEqual({
        subject_id: 1,
        source_id: 2
      });
      return route.fulfill({ status: 201, json: { id: 7 } });
    }
  });
  await page.goto("/subjects/1/references");
  const read = page.getByRole("button", { name: "Read this document" });
  await expect(read).toBeDisabled();
  await page.getByRole("searchbox").fill("problem");
  await page.getByRole("radio", { name: "Problem set" }).click();
  await read.click();
  await expect(page).toHaveURL("/subjects/1/ingestions/7");
});

test("only a document that is not in the subject can be read", async ({
  page
}) => {
  await mockApi(page, {
    ...answers,
    "GET /api/sources": [
      source(1, "Lecture notes", [1]),
      source(2, "Problem set", [2]),
      source(3, "Old notes")
    ],
    "GET /api/ingestions": [
      { id: 5, subject_id: 1, source_id: 3, step: "rejected", error: null },
      { id: 4, subject_id: 1, source_id: 1, step: "done", error: null }
    ],
    "POST /api/sources": source(1, "Lecture notes")
  });
  await page.goto("/subjects/1/references");
  await expect(page.getByRole("radio", { name: "Problem set" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Old notes" })).toBeVisible();
  await expect(page.getByRole("radio")).toHaveCount(2);
  await expect(
    page.getByText("In this subject", { exact: true })
  ).toBeVisible();

  await upload(page, pdf("copy.pdf"));
  await expect(page.getByText("already has this document")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Read this document" })
  ).toBeDisabled();
});

test("the user changes the name of a document", async ({ page }) => {
  const sources = [source(1, "Lecture notes", [1])];
  await mockApi(page, {
    ...answers,
    "GET /api/sources": (route: Route) => route.fulfill({ json: sources }),
    "PATCH /api/sources/1": (route: Route) => {
      Object.assign(sources[0]!, route.request().postDataJSON());
      return route.fulfill({ json: sources[0] });
    }
  });
  await page.goto("/subjects/1/references");
  await page
    .getByRole("button", { name: "Change the name of Lecture notes" })
    .click();
  const dialog = page.getByRole("dialog");
  const name = dialog.getByLabel("Name", { exact: true });
  await expect(name).toHaveValue("Lecture notes");
  await name.fill("  ");
  await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
  await name.fill("Algebra notes");
  await name.press("Enter");
  await expect(
    page.getByRole("listitem").filter({ hasText: "Algebra notes" })
  ).toBeVisible();
  await expect(page.getByText("Lecture notes")).toBeHidden();
});

test("an open draft blocks a new document and explains it", async ({
  page
}) => {
  await mockApi(page, {
    ...answers,
    "GET /api/ingestions": [
      { id: 4, subject_id: 1, source_id: 1, step: "review", error: null }
    ]
  });
  await page.goto("/subjects/1/references");
  await expect(page.getByText("This subject has an open draft")).toBeVisible();
  await expect(page.getByRole("radio")).toHaveCount(0);
  await page.getByRole("button", { name: "Delete Lecture notes" }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "Approve or reject the draft first."
  );
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByRole("link", { name: "Open the ingestion" }).click();
  await expect(page).toHaveURL("/subjects/1/ingestions/4");
});

test("a document in use stays, and the user sees the reason", async ({
  page
}) => {
  await mockApi(page, {
    ...answers,
    "DELETE /api/sources/1": (route: Route) =>
      route.fulfill({ status: 409, json: { detail: "The source is in use" } })
  });
  await page.goto("/subjects/1/references");
  const button = page.getByRole("button", { name: "Delete Lecture notes" });
  await button.press("Enter");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(button).toBeFocused();
  await button.click();
  // The first dialog can still be on its way out.
  await page
    .getByRole("button", { name: "Delete the document" })
    .last()
    .click();
  await expect(page.getByText("You cannot delete this document")).toBeVisible();
});

test("the user creates a subject in 3 steps", async ({ page }) => {
  await mockApi(page, {
    ...answers,
    "POST /api/subjects": { id: 1 },
    "POST /api/ingestions": { id: 7 }
  });
  await page.goto("/subjects/new");
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByText("Write a name.")).toBeVisible();
  await page.getByLabel("Name").fill("Linear algebra");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("radio", { name: "Problem set" }).click();
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page.getByLabel("Name")).toHaveValue("Linear algebra");
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByRole("radio", { name: "Problem set" })).toBeChecked();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Start to read" }).click();
  await expect(page).toHaveURL("/subjects/1/ingestions/7");
});

test("a subject does not need a document", async ({ page }) => {
  await mockApi(page, {
    ...answers,
    "POST /api/subjects": { id: 1 }
  });
  await page.goto("/subjects/new");
  await page.getByLabel("Name").fill("Linear algebra");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Create without a document" }).click();
  await expect(page).toHaveURL("/subjects/1");
  await expect(
    page.getByText("This subject has no concepts yet")
  ).toBeVisible();
});

test("the user browses the pages of a document", async ({ page }) => {
  const requests = await mockPages(page, 981);
  await page.goto("/subjects/1/references");
  await openPages(page);
  const viewer = page.getByRole("dialog", { name: "Problem set" });
  await expect(viewer.getByText("Page 1 of 981")).toBeVisible();
  await expect(
    viewer.getByRole("img", { name: "Page 1 of Problem set" })
  ).toBeVisible();
  await expect(viewer.getByText("Go to the referenced text")).toBeHidden();

  const slider = viewer.getByRole("slider", { name: "Page" });
  const number = viewer.getByRole("textbox", { name: "Page number" });
  await slider.press("ArrowRight");
  await expect(viewer.getByText("Page 2 of 981")).toBeVisible();
  await expect(number).toHaveValue("2");
  expect(requests).toHaveLength(2);

  // This waits until the panel does not move.
  await slider.hover();
  const { x, y, width, height } = (await slider.boundingBox())!;
  await page.mouse.move(x + 1, y + height / 2);
  await page.mouse.down();
  await page.mouse.move(x + width / 2, y + height / 2, { steps: 5 });
  await expect(number).toHaveValue("491");
  await expect(viewer.getByText("Page 2 of 981")).toBeVisible();
  expect(requests).toHaveLength(2);
  await page.mouse.up();
  await expect(viewer.getByText("Page 491 of 981")).toBeVisible();
  expect(requests).toHaveLength(3);

  for (const [text, result] of [
    ["12", 12],
    ["5000", 981],
    ["-3", 1],
    ["7", 7],
    ["seven", 7],
    ["", 7]
  ] as const) {
    await number.fill(text);
    await number.press("ArrowLeft");
    await expect(number).toHaveValue(text);
    await number.press("Enter");
    await expect(number).toHaveValue(String(result));
    await expect(viewer.getByText(`Page ${result} of 981`)).toBeVisible();
  }
  await number.fill("20");
  await number.blur();
  await expect(viewer.getByText("Page 20 of 981")).toBeVisible();
  await viewer.getByRole("button", { name: "Next page" }).click();
  await expect(number).toHaveValue("21");

  await page.keyboard.press("Escape");
  await openPages(page);
  await expect(viewer.getByText("Page 1 of 981")).toBeVisible();
  await expect(number).toHaveValue("1");
});

test("a document with one page has no controls", async ({ page }) => {
  await mockPages(page, 1);
  await page.goto("/subjects/new");
  await page.getByLabel("Name").fill("Linear algebra");
  await page.getByRole("button", { name: "Next" }).click();
  await openPages(page);
  const viewer = page.getByRole("dialog", { name: "Problem set" });
  await expect(viewer.getByText("Page 1 of 1")).toBeVisible();
  await expect(viewer.getByRole("slider")).toBeHidden();
  await expect(viewer.getByRole("button", { name: "Next page" })).toBeHidden();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("radio", { checked: true })).toHaveCount(0);
});

test("the viewer explains why it cannot show a document", async ({ page }) => {
  const detail = "This PDF is damaged. The app cannot show its pages.";
  await mockApi(page, {
    ...answers,
    "GET /api/sources/1/pages/1": (route: Route) =>
      route.fulfill({ status: 422, json: { detail } })
  });
  await page.goto("/subjects/1");
  await page
    .getByRole("button", { name: "Show the pages of Lecture notes" })
    .click();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText(
    detail
  );
});
