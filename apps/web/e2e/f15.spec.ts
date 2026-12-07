import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SHOTS = "test-results/f15-screens";
const AGENT_ID = "agt_00000000000000000000000001";

async function setPlan(page: Page, plan: "Free" | "Pro" | "Team") {
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("group", { name: "Plan (dev only)" }).getByRole("menuitemradio", { name: plan }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("usage-meter").first()).toContainText(plan);
}

async function axe(page: Page, include?: string) {
  const builder = new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]);
  if (include) builder.include(include);
  const results = await builder.analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
}

test.describe("settings: CI, alerts, retention", () => {
  test("a Pro workspace sees the Team upgrade for the CI gate and alerts", async ({ page }) => {
    await page.goto("/settings");
    await expect(page.getByTestId("billing-plan")).toHaveText("Pro");
    await expect(page.getByTestId("api-keys-section").getByTestId("upgrade-prompt")).toContainText("The CI gate needs Team");
    await expect(page.getByTestId("alerts-section").getByTestId("upgrade-prompt")).toContainText("Alerts needs Team");
    await expect(page.getByRole("button", { name: "Create key" })).toHaveCount(0);
  });

  test("create a key, copy it once, then only the prefix shows; revoke asks first", async ({ page }) => {
    await page.goto("/settings");
    await setPlan(page, "Team");
    const section = page.getByTestId("api-keys-section");
    await section.getByRole("button", { name: "Create key" }).click();
    await page.getByLabel("Key name").fill("Release pipeline");
    await page.getByRole("dialog").getByRole("button", { name: "Create key" }).click();
    const secret = await page.getByTestId("new-api-key").textContent();
    expect(secret).toMatch(/^hk_live_/);
    await expect(page.getByText(/only time the full key is shown/)).toBeVisible();
    await page.getByRole("button", { name: "I've saved it" }).click();
    await expect(page.getByTestId("new-api-key")).toHaveCount(0);
    await expect(section.getByTestId("api-key").first()).toContainText("Release pipeline");
    expect(await section.textContent()).not.toContain(secret!);

    await section.getByRole("button", { name: "Revoke Release pipeline" }).click();
    await expect(page.getByRole("alertdialog")).toContainText("Revoke Release pipeline?");
    await page.getByRole("alertdialog").getByRole("button", { name: "Revoke key" }).click();
    await expect(section.getByTestId("api-key").first()).toHaveAttribute("data-revoked", "true");
  });

  test("alerts: send a test, and a private URL is refused on the field", async ({ page }) => {
    await page.goto("/settings");
    await setPlan(page, "Team");
    const section = page.getByTestId("alerts-section");
    await section.getByRole("button", { name: "Send test to #voice-qa" }).click();
    await expect(section.getByText(/Test sent/)).toBeVisible();
    await section.getByRole("button", { name: "Add channel" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill("Local");
    await dialog.getByLabel(/Webhook URL/).fill("https://192.168.1.5/hook");
    await dialog.getByRole("button", { name: "Add channel" }).click();
    await expect(dialog.getByText(/private network/)).toBeVisible();
  });

  test("retention: shortening asks first", async ({ page }) => {
    await page.goto("/settings");
    await setPlan(page, "Team");
    const input = page.getByLabel(/Keep recordings and transcripts/);
    await expect(input).toHaveValue("90");
    await input.fill("30");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByRole("alertdialog")).toContainText("older than 30 days will be deleted");
    await page.getByRole("alertdialog").getByRole("button", { name: "Shorten retention" }).click();
    await expect(page.getByText("Saved.")).toBeVisible();
  });

  for (const theme of ["light", "dark"] as const) {
    test(`settings sections in ${theme}: no axe violations, screenshots`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/settings");
      await setPlan(page, "Team");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await expect(page.getByTestId("api-key").first()).toBeVisible();
      await expect(page.getByTestId("alert-channel").first()).toBeVisible();
      await expect(page.getByLabel(/Keep recordings and transcripts/)).toHaveValue("90");
      expect(await axe(page)).toEqual([]);
      await page.locator("#ci").screenshot({ path: `${SHOTS}/api-keys-${theme}.png` });
      await page.locator("#alerts").screenshot({ path: `${SHOTS}/alerts-${theme}.png` });
      await page.locator("#retention").screenshot({ path: `${SHOTS}/retention-${theme}.png` });
    });
  }
});

test.describe("imports", () => {
  async function importExample(page: Page) {
    await page.goto(`/agents/${AGENT_ID}`);
    await page.getByRole("link", { name: "Import a call" }).click();
    await expect(page).toHaveURL(new RegExp(`/agents/${AGENT_ID}/imports/new$`));
    await page.getByRole("button", { name: "Use an example" }).click();
    await expect(page.getByTestId("import-preview").getByRole("listitem")).toHaveCount(4);
    await page.getByRole("button", { name: "Import call" }).click();
    await expect(page).toHaveURL(/\/imports\/imp_/);
  }

  test("paste, preview, import, redacted detail, then a scenario", async ({ page }) => {
    await importExample(page);
    await expect(page.getByText("One claim doesn't match what the caller asked for.")).toBeVisible({ timeout: 15_000 });
    await page.getByRole("tab", { name: "Transcript" }).click();
    await expect(page.getByTestId("redaction")).toHaveCount(2);
    await page.getByRole("button", { name: "Turn into scenario" }).click();
    await expect(page.getByRole("link", { name: "Open the gauntlet" })).toHaveAttribute("href", /\/gauntlets\/gnt_/);
  });

  for (const theme of ["light", "dark"] as const) {
    test(`import detail in ${theme}: no axe violations, screenshot`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.setViewportSize({ width: 1440, height: 900 });
      await importExample(page);
      await expect(page.getByText("One claim doesn't match what the caller asked for.")).toBeVisible({ timeout: 15_000 });
      await page.getByRole("tab", { name: "Transcript" }).click();
      await expect(page.getByTestId("redaction").first()).toBeVisible();
      expect(await axe(page)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/import-detail-${theme}.png`, fullPage: true });
    });
  }
});

test("a locked test can be deleted after confirming", async ({ page }) => {
  await page.goto("/runs/run_00000000000000000000000128/calls/call_00000000000000000000000001");
  await page.getByTestId("receipt").first().getByRole("button", { name: "Lock it" }).click();
  await page.getByRole("status").filter({ hasText: "Locked as test #14" }).getByRole("link", { name: "Open locked tests" }).click();
  await page.getByRole("button", { name: /Delete locked test/ }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete locked test" }).click();
  await expect(page.getByText("No locked tests yet")).toBeVisible();
});
