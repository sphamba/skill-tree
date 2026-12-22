import { expect, test } from "vitest";
import {
  createMemoryHistory,
  createRouter,
  type RouteLocationNormalized
} from "vue-router";

import routes, { pageDirection } from "@/router/routes";

const router = createRouter({ history: createMemoryHistory(), routes });
const resolve = (path: string) =>
  router.resolve(path) as RouteLocationNormalized;
const direction = (from: string, to: string) =>
  pageDirection(resolve(to), resolve(from));

test("a slide goes forward to a deeper page and back from it", () => {
  const pages = [
    "/subjects/1",
    "/subjects/1/tree",
    "/subjects/1/concepts/2/lesson",
    "/subjects/1/concepts/2/exercises"
  ];
  for (const [index, page] of pages.slice(1).entries()) {
    expect(direction(pages[index]!, page)).toBe(1);
    expect(direction(page, pages[index]!)).toBe(-1);
  }
});

test("a different concept is forward, and the tree is always back", () => {
  const exercises = "/subjects/1/concepts/2/exercises";
  expect(direction(exercises, "/subjects/1/concepts/3/lesson")).toBe(1);
  expect(direction(exercises, "/subjects/1/concepts/3/strengthen")).toBe(1);
  expect(direction(exercises, "/subjects/1/tree/3")).toBe(-1);
});

test("the pages of a lesson have a direction, and a selection has none", () => {
  const lesson = "/subjects/1/concepts/2/lesson";
  expect(direction(lesson, `${lesson}/2`)).toBe(1);
  expect(direction(`${lesson}/3`, `${lesson}/2`)).toBe(-1);
  expect(direction("/subjects/1/tree", "/subjects/1/tree/2")).toBe(0);
  expect(direction("/subjects/1", "/subjects/2")).toBe(0);
});
