import { Notify } from "quasar";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

type Method = "get" | "post" | "put" | "patch" | "delete";
type PathWith<M extends Method> = {
  [P in keyof paths]: paths[P] extends Record<M, object> ? P : never;
}[keyof paths];
type JsonOf<T> = T extends { content: { "application/json": infer Json } }
  ? Json
  : undefined;
type Result<Operation> = Operation extends { responses: infer Responses }
  ? JsonOf<Responses[keyof Responses & (200 | 201 | 202 | 204)]>
  : never;
type Input<Operation> = (Operation extends {
  parameters: { path: infer Path };
}
  ? { path: Path }
  : unknown) &
  (Operation extends { requestBody: infer Body }
    ? { body: JsonOf<Body> }
    : unknown);

/** An error with a message for the user. The status is missing if there is no connection. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status?: number
  ) {
    super(message);
  }
}

export const connectionError = () =>
  new ApiError(
    "The app cannot connect to the server. Make sure that the server operates, then try again."
  );

export function responseError(status: number, body: string): ApiError {
  let detail: unknown;
  try {
    detail = JSON.parse(body).detail;
  } catch {
    // A proxy or a server failure does not send JSON.
  }
  if (Array.isArray(detail)) {
    const problems = detail.map(({ loc, msg }) => `${loc.at(-1)}: ${msg}`);
    return new ApiError(
      `The data is not valid. ${problems.join(". ")}`,
      status
    );
  }
  if (typeof detail === "string") {
    return new ApiError(
      status === 503 ? `A service is not available. ${detail}` : detail,
      status
    );
  }
  if (status === 413) {
    return new ApiError("The data is too large for the server.", status);
  }
  return new ApiError(
    `The server did not answer correctly (error ${status}). Try again.`,
    status
  );
}

/** Example: `api("get", "/api/subjects/{subject_id}/tree", { path: { subject_id: 1 } })` */
export async function api<M extends Method, P extends PathWith<M>>(
  method: M,
  path: P,
  ...[input]: unknown extends Input<paths[P][M]>
    ? []
    : [input: Input<paths[P][M]>]
): Promise<Result<paths[P][M]>> {
  const { path: parameters = {}, body } = (input ?? {}) as {
    path?: Record<string, string | number>;
    body?: unknown;
  };
  let response: Response;
  let text: string;
  try {
    response = await fetch(
      path.replace(/{(\w+)}/g, (_, name) =>
        encodeURIComponent(parameters[name]!)
      ),
      {
        method: method.toUpperCase(),
        ...(body !== undefined && {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body)
        })
      }
    );
    text = await response.text();
  } catch {
    throw connectionError();
  }
  if (!response.ok) throw responseError(response.status, text);
  return (text ? JSON.parse(text) : undefined) as Result<paths[P][M]>;
}

export const errorMessage = (error: unknown) =>
  error instanceof ApiError
    ? error.message
    : "The app has an internal error. Load the page again.";

/** The action replaces the Close button. */
export function notifyError(
  error: unknown,
  action: { label: string; handler?: () => void } = { label: "Close" }
) {
  if (!(error instanceof ApiError)) console.error(error);
  Notify.create({
    message: errorMessage(error),
    timeout: 10_000,
    actions: [{ ...action, color: "on-primary" }],
    attrs: { role: "alert" }
  });
}
