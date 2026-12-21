# 0003: Frontend stack

## Context

The frontend needs a component library, shared state, and type checks for templates.

## Decision

- Vue 3 with TypeScript, and pnpm for the packages.
- Quasar for the components, with the Quasar CLI (`@quasar/app-vite`). Quasar recommends the CLI over its plain Vite plugin.
- Pinia for shared state.
- The native `fetch` function for API requests.
- The development server sends `/api` requests to the backend.

## Consequences

- The Quasar CLI sets the Vite version.
- TypeScript stays at version 6, because `vue-tsc` does not work with TypeScript 7.
- The backend needs no CORS configuration in development.
