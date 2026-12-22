import type { Page, Route } from "@playwright/test";

type Answer = object | ((route: Route) => unknown);

/**
 * Gives fixed answers, so that a test does not change the database. A key is a method and
 * a path, for example `GET /api/subjects`. An answer is JSON data or a route handler.
 */
export const mockApi = (page: Page, answers: Record<string, Answer>) =>
  page.route(
    ({ pathname }) => pathname.startsWith("/api/"),
    (route, request) => {
      const { pathname } = new URL(request.url());
      const answer = answers[`${request.method()} ${pathname}`];
      if (typeof answer === "function") return answer(route);
      return answer
        ? route.fulfill({ json: answer })
        : route.fulfill({ status: 404, json: { detail: "Not found" } });
    }
  );
