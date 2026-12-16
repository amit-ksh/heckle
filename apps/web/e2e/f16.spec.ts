import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = "test-results/screenshots";

test.describe("invite page", () => {
  test("a signed-out visitor is sent to sign in and back", async ({ page, context }) => {
    await context.addCookies([{ name: "heckle-mock-auth", value: "signed-out", url: "http://localhost:3100" }]);
    await page.goto("/invite/tok_valid");
    await page.getByRole("link", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/sign-in\?redirect_url=%2Finvite%2Ftok_valid/);
    await page.getByLabel("Email").fill("ada@example.com");
    await page.getByLabel("Password").fill("correct-horse-battery");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/invite\/tok_valid$/);
    await expect(page.getByTestId("invite-workspace")).toHaveText("Acme Voice");
  });

  test("accepting joins the workspace, switches to it and opens runs", async ({ page }) => {
    await page.goto("/invite/tok_valid");
    await expect(page.getByTestId("invite-workspace")).toHaveText("Acme Voice");
    await page.getByRole("button", { name: "Accept invite" }).click();
    await expect(page).toHaveURL(/\/runs$/);
    await expect(page.getByRole("button", { name: /^Workspace: Acme Voice/ })).toBeVisible();
  });

  for (const [token, state, text] of [
    ["tok_mismatch", "mismatch", "different email"],
    ["tok_revoked", "revoked", "was revoked"],
    ["tok_used", "used", "already used"],
    ["tok_expired", "expired", "has expired"],
  ] as const) {
    test(`${state} invite shows a clear state`, async ({ page }) => {
      await page.goto(`/invite/${token}`);
      await expect(page.getByTestId(`invite-${state}`)).toContainText(text);
      await expect(page.getByRole("button", { name: "Accept invite" })).toHaveCount(0);
    });
  }

  for (const theme of ["light", "dark"] as const) {
    test(`invite in ${theme}: no axe violations, screenshot`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.goto("/invite/tok_valid");
      await expect(page.getByTestId("invite-workspace")).toBeVisible();
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/invite-${theme}.png`, fullPage: true });
    });
  }
});
