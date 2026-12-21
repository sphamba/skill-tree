.PHONY: setup dev build lint format typecheck check fix test test-e2e browsers

setup:
	pnpm install

dev build lint format typecheck check fix test:
	pnpm run $@

test-e2e:
	pnpm run test:e2e

browsers:
	pnpm exec playwright install chromium
