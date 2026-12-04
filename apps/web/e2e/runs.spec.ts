import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = "test-results/screenshots";
const RUN_ID = "run_00000000000000000000000128";
const CALL_ID = "call_00000000000000000000000001";
const GAUNTLET_ID = "gnt_00000000000000000000000001";

test.describe("runs", () => {
  test("list shows the run and opens it", async ({ page }) => {
    await page.goto("/runs");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Runs");
    const row = page.getByRole("row", { name: /Run #128/ });
    await expect(row).toBeVisible();
    await expect(row).toContainText("Clinic booking line");
    await row.click();
    await expect(page).toHaveURL(new RegExp(`/runs/${RUN_ID}$`));
  });

  test("status filter narrows the list", async ({ page }) => {
    await page.goto("/runs");
    await expect(page.getByRole("row", { name: /Run #128/ })).toBeVisible();
    await page.getByRole("tab", { name: "Cancelled" }).click();
    await expect(page.getByText("No runs match these filters.")).toBeVisible();
  });

  test("new run shows the estimate and starts the run", async ({ page }) => {
    await page.goto(`/runs/new?gauntlet=${GAUNTLET_ID}`);
    await expect(page.getByText("Estimated cost")).toBeVisible();
    await expect(page.getByText("$5.00").first()).toBeVisible();
    await page.getByRole("checkbox").first().uncheck();
    await expect(page.getByText("Scenarios (4 of 5)")).toBeVisible();
    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page).toHaveURL(new RegExp(`/runs/${RUN_ID}$`));
  });
});

test.describe("run view", () => {
  test("live status transitions from the stream until the run is done", async ({ page }) => {
    // "Judging 4 of 5" is a transient state the replayed stream moves past within a second, so polling for it
    // races on a slow machine. Record it as it appears instead, then assert it was seen.
    await page.addInitScript(() => {
      const w = window as unknown as { __sawJudging?: boolean };
      new MutationObserver(() => {
        if (document.body?.innerText.includes("Judging 4 of 5")) w.__sawJudging = true;
      }).observe(document, { childList: true, subtree: true, characterData: true });
    });
    await page.goto(`/runs/${RUN_ID}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Clinic booking line");
    await expect.poll(() => page.evaluate(() => (window as unknown as { __sawJudging?: boolean }).__sawJudging === true)).toBe(true);
    await expect(page.getByText("Run finished")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("row", { name: /Vague answers only/ })).toContainText("Inconclusive");
    await expect(page.getByRole("button", { name: "Cancel run" })).toHaveCount(0);
    await expect(page.getByText("Pass rate")).toBeVisible();
    await expect(page.getByText("Fixes verified")).toBeVisible();
  });

  test("selecting a row loads that call in the right panel", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}`);
    const panel = page.getByRole("complementary", { name: "Call detail" });
    await expect(panel.getByRole("heading", { name: "Book, then change the time" })).toBeVisible();
    await page.getByRole("row", { name: /Talk over the policy/ }).click();
    await expect(panel.getByRole("heading", { name: "Talk over the policy read-out" })).toBeVisible();
  });

  test("share report card creates a link", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}`);
    await page.getByRole("button", { name: "Share report card" }).click();
    await expect(page.getByTestId("report-card")).toContainText("/r/demo-clinic-booking-line-128");
  });

  test("cancel run is offered while the run is live", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}`);
    await expect(page.getByRole("button", { name: "Cancel run" })).toBeVisible();
  });

  test("rerun links to the new-run form for the gauntlet", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}`);
    await expect(page.getByRole("link", { name: "Rerun gauntlet" })).toHaveAttribute("href", `/runs/new?gauntlet=${GAUNTLET_ID}`);
  });

  test("on mobile a row opens the call page", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/runs/${RUN_ID}`);
    await page.getByRole("row", { name: /Book, then change the time/ }).click();
    await expect(page).toHaveURL(new RegExp(`/runs/${RUN_ID}/calls/${CALL_ID}$`));
  });
});

test.describe("call detail", () => {
  test("receipts, not a bug requires a reason, lock it toasts a link", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}/calls/${CALL_ID}`);
    await expect(page.getByRole("tab", { name: /Receipts/ })).toHaveAttribute("aria-selected", "true");
    const first = page.getByTestId("receipt").first();
    await expect(first).toContainText("Contradicted");
    await expect(first).toContainText("You're booked for Tuesday at 3 PM");

    await first.getByRole("button", { name: "Not a bug" }).click();
    await first.getByRole("button", { name: "Mark as not a bug" }).click();
    await expect(first.getByText("A reason is required.")).toBeVisible();
    await first.getByRole("button", { name: "Cancel" }).click();

    await first.getByRole("button", { name: "Lock it" }).click();
    const toast = page.getByRole("status").filter({ hasText: "Locked as test #14" });
    await expect(toast).toBeVisible();
    await toast.getByRole("link", { name: "Open locked tests" }).click();
    await expect(page).toHaveURL(/\/locked$/);
    await expect(page.getByRole("list", { name: "Locked tests" })).toContainText("Book, then change the time");
  });

  test("not a bug with a reason is saved", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}/calls/${CALL_ID}`);
    const first = page.getByTestId("receipt").first();
    await first.getByRole("button", { name: "Not a bug" }).click();
    await first.getByLabel("Why isn't this a bug?").fill("Caller really wanted 3 PM");
    await first.getByRole("button", { name: "Mark as not a bug" }).click();
    await expect(first.getByText("Marked not a bug: Caller really wanted 3 PM")).toBeVisible();
  });

  test("a waveform marker opens its receipt", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}/calls/${CALL_ID}`);
    await page.getByRole("tab", { name: "Audio" }).click();
    await expect(page.getByRole("slider", { name: /Call audio/ })).toBeVisible();
    await page.getByRole("button", { name: /^Unverified/ }).click();
    await expect(page.getByRole("tab", { name: /Receipts/ })).toHaveAttribute("aria-selected", "true");
    await expect(page.locator(".rc.is-open")).toContainText("texted you the confirmation");
  });

  test("transcript shows flags and highlights, and a turn seeks the audio", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}/calls/${CALL_ID}`);
    await page.getByRole("tab", { name: "Transcript" }).click();
    await expect(page.getByText("Contradicted: The caller changed the time")).toBeVisible();
    await expect(page.getByText("truth change: time 15:00 → 16:00")).toBeVisible();
    await page.getByRole("button", { name: "Seek audio to 01:42" }).click();
    await expect(page.getByRole("slider", { name: /Call audio/ })).toHaveAttribute("aria-valuetext", /01:42 of 03:14/);
  });

  test("timeline lists the metrics", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}/calls/${CALL_ID}`);
    await page.getByRole("tab", { name: "Timeline" }).click();
    await expect(page.getByText("Latency p50", { exact: true })).toBeVisible();
    await expect(page.getByText("Latency p95", { exact: true }).locator("xpath=following-sibling::dd")).toHaveText("3.0 s");
    await expect(page.getByText("Agent latency p50 · p95").locator("xpath=following-sibling::dd")).toHaveText("1.8 s · 3.0 s");
    await expect(page.getByText("Heckler latency p50 · p95").locator("xpath=following-sibling::dd")).toHaveText("1.0 s · 1.2 s");
    await expect(page.getByText("4.8 s")).toBeVisible();
  });

  test("tabs work from the keyboard", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}/calls/${CALL_ID}`);
    await page.getByRole("tab", { name: /Receipts/ }).focus();
    await page.keyboard.press("ArrowRight");
    await expect(page.getByRole("tab", { name: "Transcript" })).toHaveAttribute("aria-selected", "true");
  });
});

test.describe("findings and locked", () => {
  test("findings filter and link to the receipt", async ({ page }) => {
    await page.goto("/findings");
    await expect(page.getByText("Confirmed the old time")).toBeVisible();
    await page.getByRole("tab", { name: /Not a bug/ }).click();
    await expect(page.getByText("No findings with this status.")).toBeVisible();
    await page.getByRole("tab", { name: /^All/ }).click();
    await page.getByRole("link", { name: /View receipt/ }).first().click();
    await expect(page).toHaveURL(new RegExp(`/runs/${RUN_ID}/calls/${CALL_ID}\\?receipt=rcp_`));
    await expect(page.locator(".rc.is-open")).toBeVisible();
  });

  test("locked tests shows the empty state when nothing is locked", async ({ page }) => {
    await page.goto("/locked");
    await expect(page.getByTestId("empty-state")).toBeVisible();
    await expect(page.getByText(/this session/)).toHaveCount(0);
    await expect(page.getByText(/can't be listed/)).toHaveCount(0);
  });
});

test("run view and call detail have no axe violations", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const path of [`/runs/${RUN_ID}`, `/runs/${RUN_ID}/calls/${CALL_ID}`, "/findings", `/runs/new?gauntlet=${GAUNTLET_ID}`]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForTimeout(1500);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations.map((v) => `${path} ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
  }
});

for (const [name, width, height] of [["1440", 1440, 900], ["390", 390, 844]] as const) {
  test(`F7/F8 screenshots at ${name}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });
    await page.goto(`/runs/${RUN_ID}`);
    await expect(page.getByText("Run finished")).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${SHOTS}/f7-run-view-${name}.png`, fullPage: true });

    await page.goto(`/runs/${RUN_ID}/calls/${CALL_ID}`);
    await expect(page.getByTestId("receipt").first()).toBeVisible();
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${SHOTS}/f8-call-receipts-${name}.png`, fullPage: true });
    await page.getByRole("tab", { name: "Transcript" }).click();
    await page.screenshot({ path: `${SHOTS}/f8-call-transcript-${name}.png`, fullPage: true });
    await page.getByRole("tab", { name: "Audio" }).click();
    await page.screenshot({ path: `${SHOTS}/f8-call-audio-${name}.png`, fullPage: true });

    await page.goto("/runs");
    await expect(page.getByRole("row", { name: /Run #128/ })).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/f7-runs-${name}.png`, fullPage: true });
    await page.goto(`/runs/new?gauntlet=${GAUNTLET_ID}`);
    await expect(page.getByText("Estimated cost")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/f7-new-run-${name}.png`, fullPage: true });
  });
}
