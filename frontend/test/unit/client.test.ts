import { afterEach, expect, test, vi } from "vitest";

import { api, ApiError, errorMessage, responseError } from "@/api/client";
import { failureText, rejectionText } from "@/uploads";

afterEach(() => vi.unstubAllGlobals());

const detail = (value: unknown) => JSON.stringify({ detail: value });

test.each([
  [
    409,
    detail("The subject has an open ingestion."),
    "The subject has an open ingestion."
  ],
  [502, detail("The LLM did not answer."), "The LLM did not answer."],
  [503, detail("Set LLM_MODEL."), "A service is not available. Set LLM_MODEL."],
  [
    422,
    detail([{ loc: ["body", "title"], msg: "Too short" }]),
    "The data is not valid. title: Too short"
  ],
  [413, "<html>", "The data is too large for the server."],
  [500, "", "The server did not answer correctly (error 500). Try again."]
])("error %i with %s has a clear message", (status, body, message) => {
  expect(responseError(status, body).message).toBe(message);
});

test("a request fills the path, sends JSON and returns the data", async () => {
  const fetchMock = vi.fn(async () => Response.json({ id: 3 }));
  vi.stubGlobal("fetch", fetchMock);
  await api("get", "/api/subjects/{subject_id}/tree", {
    path: { subject_id: 7 }
  });
  expect(fetchMock).toHaveBeenLastCalledWith("/api/subjects/7/tree", {
    method: "GET"
  });

  const body = { subject_id: 1, source_id: 2 };
  expect(await api("post", "/api/ingestions", { body })).toEqual({ id: 3 });
  expect(fetchMock).toHaveBeenLastCalledWith(
    "/api/ingestions",
    expect.objectContaining({ body: JSON.stringify(body) })
  );
});

test("a failed request gives an ApiError with the status", async () => {
  vi.stubGlobal(
    "fetch",
    async () => new Response(detail("No."), { status: 409 })
  );
  await expect(api("get", "/api/subjects")).rejects.toMatchObject({
    status: 409,
    message: "No."
  });
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("fetch failed")));
  await expect(api("get", "/api/subjects")).rejects.toThrow("cannot connect");
});

test("an internal error does not show its text", () => {
  expect(errorMessage(new TypeError("x is undefined"))).not.toContain("x is");
  expect(errorMessage(new ApiError("Clear"))).toBe("Clear");
});

test("the uploads explain each problem", () => {
  expect(rejectionText("accept")).toContain("not a PDF, PNG, JPEG or WebP");
  expect(rejectionText("max-file-size")).toContain("larger than 100 MiB");
  expect(rejectionText("duplicate")).toContain("already");
  expect(failureText(0, "")).toContain("cannot connect");
  expect(failureText(413, "")).toBe(rejectionText("max-file-size"));
  expect(failureText(415, detail("Bad type"))).toBe(rejectionText("accept"));
  expect(failureText(503, detail("Disk"))).toContain("Disk");
});
