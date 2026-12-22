import { mount } from "@vue/test-utils";
import { expect, test, vi } from "vitest";

import MarkdownText from "@/components/MarkdownText.vue";
import { renderMarkdown } from "@/markdown";
import { mergeByPage } from "@/references";

test.each([
  "<img src=x onerror=alert(1)>",
  "<script>alert(1)</script>",
  "[link](javascript:alert(1))",
  "[link](data:text/html,x)",
  "[link](concept:42/../x) and [link](concept:javascript)",
  "![image](https://example.org/x.png)",
  '$\\href{javascript:alert(1)}{x}$ and $\\htmlData{x=1}{y}$ and $"><img src=x>$'
])("does not run or load content of %s", async text => {
  const page = mount(MarkdownText, { props: { text: `${text} $a$` } });
  await vi.waitFor(() => expect(page.find(".katex").exists()).toBe(true));
  expect(page.find("img, script, [onerror], [data-x]").exists()).toBe(false);
  for (const link of page.findAll("a")) {
    expect(link.attributes("href")).toMatch(/^https:/);
  }
});

test("opens links in a new tab without access to the app", () => {
  const html = renderMarkdown("[link](https://example.org)");
  expect(html).toContain('target="_blank"');
  expect(html).toContain('rel="noopener noreferrer"');
});

test("a link to a concept gives its id and stays in the app", async () => {
  const page = mount(MarkdownText, {
    props: { text: "A [**linear** map](concept:42) and $a$" }
  });
  const link = page.get("a");
  expect(link.attributes("target")).toBeUndefined();
  const click = new MouseEvent("click", { bubbles: true, cancelable: true });
  link.get("strong").element.dispatchEvent(click);
  expect(click.defaultPrevented).toBe(true);
  expect(page.emitted("concept")).toEqual([[42]]);
});

test("shows inline and display equations, also with an error in one", async () => {
  const page = mount(MarkdownText, {
    props: { text: "**Sum** $a+b$\n\n$$\\int f$$\n\n\\(\\wrong\\) costs 5$" }
  });
  await vi.waitFor(() =>
    expect(page.findAll(".katex").length).toBeGreaterThanOrEqual(2)
  );
  expect(page.find("strong").text()).toBe("Sum");
  expect(page.find(".katex-display").exists()).toBe(true);
  expect(page.text()).toContain("costs 5$");
});

test("joins the boxes of references to the same page", () => {
  const box = { left: 0, top: 0, right: 1, bottom: 1 };
  const reference = (page_number: number) => ({
    source_id: 1,
    source_title: "Linear algebra",
    page_number,
    boxes: [box]
  });
  const pages = mergeByPage([reference(2), reference(1), reference(2)]);
  expect(pages.map(page => [page.page_number, page.boxes.length])).toEqual([
    [2, 2],
    [1, 1]
  ]);
});
