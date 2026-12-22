import { afterEach, expect, test, vi } from "vitest";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

test("prepares the names for the Host header", async () => {
  vi.stubEnv("ALLOWED_HOSTS", "My-Computer.local, .ts.test., app.test:9000,");
  const { allowedHosts } = await import("../../env");
  expect(allowedHosts).toEqual([
    "my-computer.local",
    "my-computer.local.",
    "ts.test",
    "ts.test.",
    "app.test",
    "app.test."
  ]);
});

test("accepts only an IP address to listen on", async () => {
  vi.stubEnv("APP_HOST", "::1");
  expect((await import("../../env")).appHost).toBe("::1");
  vi.resetModules();
  vi.stubEnv("APP_HOST", "my-computer.local");
  await expect(import("../../env")).rejects.toThrow("must be an IP address");
});
