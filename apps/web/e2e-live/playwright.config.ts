import { defineConfig, devices } from "@playwright/test";

/**
 * Opt-in smoke suite against a REAL API (simulated telephony) and users signed up through the Amplify auth API.
 * Never part of the default `pnpm e2e`. Run with `pnpm e2e:live` (see apps/web/README.md).
 */
if (!process.env.AMPLIFY_BACKEND_URL || !process.env.AMPLIFY_BACKEND_PUBLISHABLE_KEY) {
  throw new Error("The live suite signs up through the Amplify auth API. Set AMPLIFY_BACKEND_URL and AMPLIFY_BACKEND_PUBLISHABLE_KEY (see apps/web/README.md).");
}
if (process.env.LIVE_API !== "1") {
  throw new Error("The live suite talks to a real API. Set LIVE_API=1 to run it (see apps/web/README.md).");
}

const WEB_URL = process.env.LIVE_WEB_URL ?? "http://localhost:5000";

export default defineConfig({
  testDir: ".",
  testMatch: /.*\.live\.ts$/,
  timeout: 10 * 60_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: "list",
  use: { baseURL: WEB_URL, trace: "retain-on-failure", ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
  // Starts the app against the real API unless one is already running at LIVE_WEB_URL.
  webServer: {
    command: "pnpm exec next dev -p 5000",
    url: WEB_URL,
    reuseExistingServer: true,
    timeout: 180_000,
    env: {
      NEXT_PUBLIC_USE_MOCKS: "false",
      NEXT_PUBLIC_API_URL: process.env.E2E_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
      // The hosted Amplify build maps AMPLIFY_BACKEND_* to NEXT_PUBLIC_*; next.config.ts does the same locally.
      AMPLIFY_BACKEND_URL: process.env.AMPLIFY_BACKEND_URL,
      AMPLIFY_BACKEND_PUBLISHABLE_KEY: process.env.AMPLIFY_BACKEND_PUBLISHABLE_KEY,
    },
  },
});
