import { defineConfig, devices } from "@playwright/test";

/**
 * Opt-in smoke suite against a REAL API (simulated telephony) and real Clerk test users.
 * Never part of the default `pnpm e2e`. Run with `pnpm e2e:live` (see apps/web/README.md).
 */
if (process.env.LIVE_API !== "1") {
  throw new Error("The live suite talks to a real API. Set LIVE_API=1 to run it (see apps/web/README.md).");
}

const WEB_URL = process.env.LIVE_WEB_URL ?? "http://localhost:3000";

export default defineConfig({
  testDir: ".",
  testMatch: /.*\.live\.ts$/,
  globalSetup: "./global-setup.ts",
  timeout: 10 * 60_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: "list",
  use: { baseURL: WEB_URL, trace: "retain-on-failure", ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
  // Starts the app against the real API unless one is already running at LIVE_WEB_URL.
  webServer: {
    command: "pnpm exec next dev -p 3000",
    url: WEB_URL,
    reuseExistingServer: true,
    timeout: 180_000,
    env: { NEXT_PUBLIC_USE_MOCKS: "false" },
  },
});
