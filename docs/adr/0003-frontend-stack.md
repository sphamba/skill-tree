# 0003: Frontend stack

## Context

The frontend needs a component library, shared state, and type checks for templates.

## Decision

- Vue 3 with TypeScript, and pnpm for the packages.
- Quasar for the components, with the Quasar CLI (`@quasar/app-vite`). Quasar recommends the CLI over its plain Vite plugin.
- Pinia for state that pages share.
- Vue Router in history mode. Each page has a URL with the ids that it needs, and its code loads when the user opens it.
- One function, `api()` in `src/api/client.ts`, for API requests. It uses the native `fetch` function and the generated types, and changes each failure into an error with a message for the user. The uploads use `QUploader`, because `fetch` gives no upload progress.
- Polling for the state of an ingestion, only while the page is visible and the app works.
- The development server sends `/api` requests to the backend.

## Consequences

- The Quasar CLI sets the Vite version.
- TypeScript stays at version 6, because `vue-tsc` does not work with TypeScript 7.
- The backend needs no CORS configuration.
- The server of the built frontend must send `index.html` for each path that is not a file or an API route. See [0002](0002-backend-stack.md#built-frontend).
- The app operates over HTTP on addresses that are not `localhost`. Thus, the code must not use browser functions that need a secure context, for example `crypto.randomUUID` or the clipboard.
