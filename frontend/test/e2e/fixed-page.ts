import { expect, type Page } from "@playwright/test";

/** The part of a page that scrolls between the header and the footer. */
export const pageContent = (page: Page) => page.locator(".page-content");

export const contentScroll = (page: Page) =>
  pageContent(page).evaluate(({ scrollTop }) => Math.round(scrollTop));

export const scrollToEnd = (page: Page) =>
  pageContent(page).evaluate(element =>
    element.scrollTo(0, element.scrollHeight)
  );

/** The distance that the document can scroll. */
export const documentRange = (page: Page) =>
  page.evaluate(
    () => document.documentElement.scrollHeight - window.innerHeight
  );

export async function expectFixedPage(page: Page) {
  await expect.poll(() => documentRange(page)).toBe(0);
  await expect(page.locator(".q-footer")).toBeInViewport({ ratio: 1 });
}
