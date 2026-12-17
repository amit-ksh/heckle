import AxeBuilder from "@axe-core/playwright";
import { expect, test, type BrowserContext } from "@playwright/test";

const SHOTS = "test-results/screenshots";
const RUN_ID = "run_00000000000000000000000128";

async function signOutMock(context: BrowserContext) {
  await context.addCookies([{ name: "heckle-mock-auth", value: "signed-out", url: "http://localhost:3100" }]);
}

test.describe("auth", () => {
  test("signed-out visitors are redirected from app routes to sign-in", async ({ page, context }) => {
    await signOutMock(context);
    await page.goto("/agents");
    await expect(page).toHaveURL(/\/sign-in\?redirect_url=%2Fagents/);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Welcome back.");
  });

  test("marketing, /get-heckled stay public when signed out", async ({ page, context }) => {
    await signOutMock(context);
    await page.goto("/");
    await expect(page).toHaveURL(/\/$/);
    await page.goto("/get-heckled");
    await expect(page).toHaveURL(/\/get-heckled/);
  });

  test("sign-in validates, shows a friendly error, then signs in with email and password", async ({ page, context }) => {
    await signOutMock(context);
    await page.goto("/sign-in");
    await expect(page.getByRole("button", { name: /google/i })).toHaveCount(0);
    await expect(page.getByLabel("Password")).toHaveAttribute("type", "password");

    await page.getByLabel("Email").fill("not-an-email");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.getByText("Enter a valid email address.")).toBeVisible();
    await expect(page.getByText("Enter your password.")).toBeVisible();

    await page.getByLabel("Email").fill("ada@example.com");
    await page.getByLabel("Password").fill("wrong-password");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.getByRole("alert").filter({ hasText: "email and password don't match" })).toBeVisible();

    await page.getByLabel("Password").fill("correct-horse-battery");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/runs$/);
  });

  test("sign-up needs a name and a 10-character password, then lands in the app", async ({ page, context }) => {
    await signOutMock(context);
    await page.goto("/sign-up");
    await page.getByLabel("Name").fill("Ada");
    await page.getByLabel("Email").fill("ada@example.com");
    await page.getByLabel("Password").fill("short");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Use at least 10 characters.")).toBeVisible();
    await page.getByLabel(/^Password/).fill("long-enough-password");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/runs$/);
  });

  test("forgot and reset password pages work", async ({ page, context }) => {
    await signOutMock(context);
    await page.goto("/sign-in");
    await page.getByRole("link", { name: "Forgot your password?" }).click();
    await expect(page).toHaveURL(/\/forgot-password$/);
    await page.getByLabel("Email").fill("ada@example.com");
    await page.getByRole("button", { name: "Send reset link" }).click();
    await expect(page.getByText(/If an account uses ada@example.com/)).toBeVisible();

    await page.goto("/reset-password?token=tok_123");
    await page.getByLabel(/^New password/).fill("long-enough-password");
    await page.getByLabel("Confirm new password").fill("a-different-password");
    await page.getByRole("button", { name: "Change password" }).click();
    await expect(page.getByText("The passwords don't match.")).toBeVisible();
    await page.getByLabel(/^Confirm new password/).fill("long-enough-password");
    await page.getByRole("button", { name: "Change password" }).click();
    await expect(page.getByText(/password is changed/)).toBeVisible();
  });

  test("the account menu shows the session user and renames them", async ({ page }) => {
    await page.goto("/runs");
    await page.getByRole("button", { name: "Account menu" }).click();
    await expect(page.getByText("dev@heckle.local")).toBeVisible();
    await page.getByRole("menuitem", { name: "Account" }).click();
    const dialog = page.getByRole("dialog", { name: "Account" });
    await dialog.getByLabel("Name").fill("Ada Lovelace");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toBeHidden();
    await page.getByRole("button", { name: "Account menu" }).click();
    await expect(page.getByText("Ada Lovelace")).toBeVisible();
  });

  test("already signed in shows a continue panel", async ({ page }) => {
    await page.goto("/sign-in");
    await expect(page.getByText(/already signed in/)).toBeVisible();
    await expect(page.getByRole("link", { name: "Continue to Heckle" })).toHaveAttribute("href", "/runs");
  });

  test("sign out returns to sign-in and blocks the app", async ({ page }) => {
    await page.goto("/runs");
    await page.getByRole("button", { name: "Account menu" }).click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/sign-in/);
    await page.goto("/agents");
    await expect(page).toHaveURL(/\/sign-in/);
  });

  for (const path of ["/sign-in", "/sign-up", "/forgot-password", "/reset-password?token=t"]) {
    test(`${path} has no axe violations`, async ({ page, context }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await signOutMock(context);
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
    });
  }
});

test.describe("app shell", () => {
  test("navigation highlights the active item", async ({ page }) => {
    await page.goto("/agents");
    const side = page.locator("aside.hk-side");
    await expect(side.getByRole("link", { name: "Agents" })).toHaveAttribute("aria-current", "page");
    await expect(side.getByRole("link", { name: /Hecklers/ })).not.toHaveAttribute("aria-current", "page");

    await side.getByRole("link", { name: /Hecklers/ }).click();
    await expect(page).toHaveURL(/\/hecklers$/);
    await expect(side.getByRole("link", { name: /Hecklers/ })).toHaveAttribute("aria-current", "page");
    await expect(side.getByRole("link", { name: "Agents" })).not.toHaveAttribute("aria-current", "page");

    await side.getByRole("link", { name: "Settings" }).click();
    await expect(side.getByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
  });

  test("run detail keeps Runs highlighted", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}`);
    await expect(page.locator("aside.hk-side").getByRole("link", { name: /Runs/ })).toHaveAttribute("aria-current", "page");
  });

  test("theme toggle switches Light, Dark and System", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await page.goto("/agents");
    // System is the default and follows the OS.
    await expect(page.getByRole("tab", { name: "System" })).toHaveAttribute("aria-selected", "true");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.getByRole("tab", { name: "Light" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.getByRole("tab", { name: "Dark" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.emulateMedia({ colorScheme: "light" });
    await page.getByRole("tab", { name: "System" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  });

  test("placeholder routes show a header and an empty state", async ({ page }) => {
    for (const [path, title] of [
      ["/locked", "Locked tests"],
      ["/reports", "Report cards"],
    ] as const) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
      await expect(page.getByTestId("empty-state")).toBeVisible();
    }
  });

  test("mobile drawer opens the nav", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/agents");
    await page.getByRole("button", { name: "Menu", exact: true }).click();
    await page.locator("aside.hk-side").getByRole("link", { name: /Runs/ }).click();
    await expect(page).toHaveURL(/\/runs$/);
  });

  test("shell has no axe violations", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/runs");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Runs");
    await expect(page.getByRole("cell", { name: /Clinic booking line/ }).first()).toBeVisible();
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
  });
});

test.describe("account menu and settings", () => {
  test("avatar menu is keyboard accessible and holds the account actions", async ({ page }) => {
    await page.goto("/agents");
    const button = page.getByRole("button", { name: "Account menu" });
    await button.focus();
    await page.keyboard.press("Enter");
    const menu = page.getByRole("menu", { name: "Account" });
    await expect(menu).toBeVisible();
    await expect(page.getByText("Dev User")).toBeVisible();
    await expect(page.getByText("dev@heckle.local")).toBeVisible();
    await expect(menu.getByRole("menuitem", { name: "Settings" })).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(menu.getByRole("menuitem", { name: "Account" })).toBeFocused();
    await page.keyboard.press("ArrowUp");
    await expect(menu.getByRole("menuitem", { name: "Settings" })).toBeFocused();
    await page.keyboard.press("End");
    await expect(menu.getByRole("menuitem", { name: "Sign out" })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(menu).toBeHidden();
    await expect(button).toBeFocused();

    await button.click();
    await menu.getByRole("menuitemradio", { name: "Dark" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await menu.getByRole("menuitem", { name: "Settings" }).click();
    await expect(page).toHaveURL(/\/settings$/);
  });

  for (const theme of ["light", "dark"] as const) {
    test(`open menu has readable hover and no axe violations in ${theme}`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.goto("/agents");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await page.getByRole("button", { name: "Account menu" }).click();
      const item = page.getByRole("menuitem", { name: "Account" });
      await item.hover();
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/user-menu-${theme}.png` });
    });
  }

  for (const [name, width, height] of [["1440", 1440, 900], ["390", 390, 844]] as const) {
    test(`settings page sections at ${name} have no axe violations`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize({ width, height });
      await page.goto("/settings");
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Settings");
      await expect(page.getByText("Personal workspace").first()).toBeVisible();
      await expect(page.getByTestId("telephony-status")).toHaveText("Simulated calls (no Twilio connected)");
      await expect(page.getByText("Contradicted claims")).toBeVisible();
      await expect(page.getByRole("button", { name: "Delete workspace" })).toBeDisabled();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/settings-${name}.png`, fullPage: true });
    });
  }

  test("claiming a public heckle after sign-up opens its report", async ({ page }) => {
    await page.goto("/claim?claim=signup_demo_token_900&heckle=pub_00000000000000000000000900");
    await expect(page).toHaveURL(new RegExp(`/runs/${RUN_ID}$`), { timeout: 10_000 });
  });
});

test.describe("MSW-backed lists", () => {
  test("runs list renders the fixture run and opens its detail", async ({ page }) => {
    await page.goto("/runs");
    const row = page.getByRole("row", { name: /Run #128/ });
    await expect(row).toBeVisible();
    await row.click();
    await expect(page).toHaveURL(new RegExp(`/runs/${RUN_ID}$`));
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Clinic booking line");
    await expect(page.getByRole("table").getByText("Book, then change the time")).toBeVisible();
  });

  test("run detail replays the SSE sequence until the run is done", async ({ page }) => {
    await page.goto(`/runs/${RUN_ID}`);
    await expect(page.getByText("Run finished")).toBeVisible({ timeout: 15_000 });
    // The mocked stream finishes the fourth call as inconclusive.
    await expect(page.getByRole("row", { name: /Vague answers only/ })).toContainText("Inconclusive");
  });

  test("agents, hecklers and findings render fixtures", async ({ page }) => {
    await page.goto("/agents");
    await expect(page.getByText("Clinic booking line").first()).toBeVisible();
    await expect(page.getByText("+14155550142")).toBeVisible();
    await page.goto("/hecklers");
    await expect(page.getByRole("heading", { name: "The Mind-Changer" })).toBeVisible();
    await expect(page.getByRole("list", { name: "Behaviour hecklers" }).getByRole("listitem")).toHaveCount(7);
    await expect(page.getByRole("list", { name: "Security hecklers" }).getByRole("listitem")).toHaveCount(4);
    await page.goto("/findings");
    await expect(page.getByText("Confirmed the old time")).toBeVisible();
  });
});

for (const [name, width, height] of [["1440", 1440, 900], ["390", 390, 844]] as const) {
  test(`screenshots at ${name}`, async ({ page, context }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });

    await signOutMock(context);
    await page.goto("/sign-in");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/sign-in-${name}.png`, fullPage: true });

    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.getByText("Enter your password.")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/sign-in-errors-${name}.png`, fullPage: true });

    await context.clearCookies();
    await page.goto("/runs");
    await expect(page.getByRole("cell", { name: /Clinic booking line/ }).first()).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/shell-runs-${name}.png`, fullPage: true });

    await page.goto("/reports");
    await expect(page.getByTestId("empty-state")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/shell-empty-${name}.png`, fullPage: true });

    await page.goto("/");
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `${SHOTS}/hero-${name}.png`, clip: { x: 0, y: 0, width, height: Math.min(height * 1.6, 1300) } });
  });
}
