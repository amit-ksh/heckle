import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SHOTS = "test-results/screenshots";
const RUN_ID = "run_00000000000000000000000128";
const CALL_ID = "call_00000000000000000000000001";
const AGENT_ID = "agt_00000000000000000000000001";
const TOKEN = "demo-clinic-booking-line-128";

/** Lock the fixture finding from the call page, then land on /locked by client navigation. */
async function lockAndOpen(page: Page) {
  await page.goto(`/runs/${RUN_ID}/calls/${CALL_ID}`);
  await page.getByTestId("receipt").first().getByRole("button", { name: "Lock it" }).click();
  await page.getByRole("status").filter({ hasText: "Locked as test #14" }).getByRole("link", { name: "Open locked tests" }).click();
  await expect(page).toHaveURL(/\/locked$/);
}

async function verifyOn(page: Page, version: RegExp) {
  await page.getByRole("button", { name: "Verify on version…" }).click();
  const select = page.getByLabel("Agent version");
  await expect(select.locator("option")).not.toHaveCount(0);
  await select.selectOption({ label: (await select.locator("option").allTextContents()).find((t) => version.test(t))! });
  await page.getByRole("button", { name: "Verify", exact: true }).click();
}

test.describe("fix loop", () => {
  test("verify on v3 shows Fix verified with before and after side by side", async ({ page }) => {
    await lockAndOpen(page);
    const row = page.getByTestId("locked-test");
    await expect(row).toContainText("Book, then change the time");
    await expect(row).toContainText("Not verified yet");
    await verifyOn(page, /v3/);
    await expect(page.getByTestId("verify-pending")).toBeVisible();
    const result = page.getByTestId("verify-result");
    await expect(result).toHaveAttribute("data-outcome", "fix_verified", { timeout: 10_000 });
    const compare = result.getByTestId("fix-compare");
    await expect(compare).toContainText("Before · v2");
    await expect(compare).toContainText("After · v3");
    await expect(row.getByText("Fix verified").first()).toBeVisible();
  });

  test("a call that couldn't connect is not a failure", async ({ page }) => {
    await lockAndOpen(page);
    // Make a new version first: the mock agent never picks up for it.
    // Client navigation only: the mock API's state lives in this page.
    await page.getByRole("link", { name: "Agents", exact: true }).first().click();
    await page.getByRole("link", { name: "Clinic booking line" }).click();
    await page.getByLabel("What changed").fill("flaky");
    await page.getByRole("button", { name: "New version" }).click();
    await expect(page.getByText(/Version v4 created/)).toBeVisible();
    await page.getByRole("link", { name: "Locked tests" }).first().click();
    await expect(page).toHaveURL(/\/locked$/);
    await verifyOn(page, /v4/);
    const result = page.getByTestId("verify-result");
    await expect(result).toHaveAttribute("data-outcome", "couldnt_connect", { timeout: 10_000 });
    await expect(result).toContainText("not a failure of v4");
    await expect(result).not.toContainText("Still failing");
  });

  test("agent page compares two versions per scenario", async ({ page }) => {
    await page.goto(`/agents/${AGENT_ID}`);
    const table = page.getByRole("table", { name: /Scenario results/ });
    await expect(table).toBeVisible();
    await expect(table.getByRole("row", { name: /Cancel and rebook/ }).or(table.getByRole("row").nth(3))).toContainText(/Fixed|No change|Not comparable/);
    await expect(table.getByText("Fixed")).toHaveCount(1);
  });
});

test.describe("public pages (signed out)", () => {
  test.beforeEach(async ({ context }) => {
    await context.addCookies([{ name: "heckle-mock-auth", value: "signed-out", url: "http://localhost:3100" }]);
  });

  test("report card renders without the app shell", async ({ page }) => {
    await page.goto(`/r/${TOKEN}`);
    await expect(page.getByRole("heading", { level: 1, name: "Clinic booking line" })).toBeVisible();
    await expect(page.getByTestId("public-receipt")).toContainText("Contradicted");
    await expect(page.getByRole("link", { name: /Heckle your own agent/ }).first()).toHaveAttribute("href", "/get-heckled");
    await expect(page.getByRole("navigation", { name: /app|primary/i })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Runs", exact: true })).toHaveCount(0);
  });

  test("unknown token gives the friendly 404 state", async ({ page }) => {
    await page.goto("/r/not-a-real-token");
    await expect(page.getByTestId("report-not-found")).toBeVisible();
    await expect(page.getByRole("heading", { name: "This report card isn't available." })).toBeVisible();
  });

  test("get-heckled validates, rate limits, then runs the live flow to a teaser", async ({ page }) => {
    await page.goto("/get-heckled");
    await page.getByRole("button", { name: "Heckle my agent" }).click();
    await expect(page.getByText(/Enter the number with its country code/)).toBeVisible();
    await expect(page.getByText("Say in one line what your agent does.")).toBeVisible();

    await page.getByLabel("Your agent's number").fill("+1 415 555 0429");
    await page.getByLabel(/^What does the agent do/).fill("Books dental visits.");
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Heckle my agent" }).click();
    await expect(page.getByText(/Try again in 1 minute 30 seconds/)).toBeVisible();

    await page.getByLabel("Your agent's number").fill("+1 415 555 0142");
    await page.getByRole("button", { name: "Heckle my agent" }).click();
    await expect(page.getByTestId("heckle-live")).toBeVisible();
    await expect(page.getByTestId("heckle-teaser")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("link", { name: "Sign up to see the full report" }).first()).toHaveAttribute("href", /\/sign-up\?claim=signup_demo_token_900/);
  });

  test("pages have no axe violations", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    for (const path of [`/r/${TOKEN}`, "/r/not-a-real-token", "/get-heckled"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForTimeout(1200);
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${path} ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
    }
  });
});

for (const [name, width, height] of [
  ["1440", 1440, 900],
  ["768", 768, 1024],
  ["390", 390, 844],
] as const) {
  test(`F9/F10 screenshots at ${name}`, async ({ page, context }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });

    await lockAndOpen(page);
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${SHOTS}/f9-locked-${name}.png`, fullPage: true });
    await verifyOn(page, /v3/);
    await expect(page.getByTestId("verify-pending")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/f9-verify-pending-${name}.png`, fullPage: true });
    await expect(page.getByTestId("verify-result")).toHaveAttribute("data-outcome", "fix_verified", { timeout: 10_000 });
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${SHOTS}/f9-fix-compare-${name}.png`, fullPage: true });

    await page.goto(`/agents/${AGENT_ID}`);
    await expect(page.getByRole("table", { name: /Scenario results/ })).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/f9-version-compare-${name}.png`, fullPage: true });

    await context.addCookies([{ name: "heckle-mock-auth", value: "signed-out", url: "http://localhost:3100" }]);
    await page.goto(`/r/${TOKEN}`);
    await expect(page.getByTestId("public-receipt")).toBeVisible();
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${SHOTS}/f10-report-card-${name}.png`, fullPage: true });

    await page.goto("/r/not-a-real-token");
    await expect(page.getByTestId("report-not-found")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/f10-report-404-${name}.png`, fullPage: true });

    await page.goto("/get-heckled");
    await expect(page.getByRole("button", { name: "Heckle my agent" })).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/f10-get-heckled-${name}.png`, fullPage: true });
    await page.getByLabel("Your agent's number").fill("+1 415 555 0142");
    await page.getByLabel(/^What does the agent do/).fill("Books dental visits.");
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Heckle my agent" }).click();
    await expect(page.getByTestId("heckle-live")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/f10-get-heckled-live-${name}.png`, fullPage: true });
    await expect(page.getByTestId("heckle-teaser")).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${SHOTS}/f10-get-heckled-teaser-${name}.png`, fullPage: true });
  });
}
