import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SHOTS = "test-results/screenshots";

async function setRole(page: Page, role: "Admin" | "Tester" | "Viewer") {
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitemradio", { name: role }).click();
  await page.keyboard.press("Escape");
}

test.describe("heckler builder", () => {
  test("pick a base, turn a dial, save and preview", async ({ page }) => {
    await page.goto("/hecklers");
    await expect(page.getByRole("heading", { name: "Security" })).toBeVisible();
    await expect(page.getByTestId("security-badge").first()).toBeVisible();
    await page.getByRole("link", { name: "New heckler" }).click();
    await expect(page).toHaveURL(/\/hecklers\/new$/);

    await page.getByRole("button", { name: "Use as base: The Mind-Changer" }).click();
    await expect(page.getByLabel("Name")).toHaveValue("The Mind-Changer (custom)");
    await expect(page.getByText("overridden", { exact: true })).toHaveCount(0);

    await page.getByLabel("Interruption").fill("5");
    await expect(page.getByTestId("readout-interruption_rate")).toHaveText("Interrupts about every other turn");
    await page.getByLabel("Opening line").fill("Hello, quick one.");
    await expect(page.getByText("overridden", { exact: true })).toHaveCount(2);

    await page.getByRole("button", { name: "Try it" }).click();
    const turns = page.getByTestId("preview-turns");
    await expect(turns).toBeVisible();
    await expect(turns.getByText(/Truth changes: time 15:00/)).toBeVisible();
    await expect(page).toHaveURL(/\/hecklers\/hkl_.*\/edit$/);
    await expect(page.getByRole("button", { name: "Delete heckler" })).toBeVisible();

    await page.getByRole("button", { name: "Delete heckler" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete heckler" }).click();
    await expect(page).toHaveURL(/\/hecklers$/);
  });

  test("a library heckler offers Duplicate, not Edit or Delete", async ({ page }) => {
    await page.goto("/hecklers");
    await page.getByRole("button", { name: "Details for The Injector" }).click();
    const drawer = page.getByRole("dialog", { name: "The Injector details" });
    await expect(drawer.getByRole("link", { name: "Duplicate to customise" })).toBeVisible();
    await drawer.getByRole("link", { name: "Duplicate to customise" }).click();
    await expect(page.getByLabel("Name")).toHaveValue("The Injector (custom)");
    await expect(page.getByLabel("Category")).toHaveValue("security");
  });

  test("unsaved changes ask before leaving", async ({ page }) => {
    await page.goto("/hecklers/new");
    await page.getByLabel("Name").fill("Half done");
    await page.getByRole("link", { name: "Agents" }).first().click();
    await expect(page.getByRole("alertdialog")).toContainText("Leave without saving?");
    await page.getByRole("button", { name: "Keep editing" }).click();
    await expect(page).toHaveURL(/\/hecklers\/new$/);
  });

  for (const theme of ["light", "dark"] as const) {
    test(`builder in ${theme}: no axe violations, screenshot`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/hecklers/new");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await page.getByRole("button", { name: "Use as base: The Data Fisher" }).click();
      await page.getByLabel("Hostility").fill("6");
      await page.getByLabel("Opening line").fill("Hi, I'm calling about my wife's appointment.");
      await page.getByRole("button", { name: "Try it" }).click();
      await expect(page.getByTestId("preview-turns")).toBeVisible();
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/builder-${theme}.png`, fullPage: true });
    });
  }
});

test.describe("team and roles", () => {
  test("settings lists members; admins can open Invite and manage", async ({ page }) => {
    await page.goto("/settings");
    const table = page.getByRole("table", { name: "Members" });
    await expect(table.getByRole("row")).toHaveCount(4);
    await expect(table.getByText("Tess Tester")).toBeVisible();
    await expect(page.getByTestId("my-role")).toHaveText("Admin");
    await page.getByRole("button", { name: "Invite and manage" }).click();
    const dialog = page.getByRole("dialog", { name: "Invite and manage" });
    await dialog.getByLabel("Email address").fill("new@heckle.local");
    await dialog.getByRole("button", { name: "Send invitation" }).click();
    await expect(dialog.getByText("new@heckle.local (Tester)")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  });

  test("a viewer is read-only; the role survives a reload", async ({ page }) => {
    await page.goto("/agents");
    await expect(page.getByRole("link", { name: "Start a run" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Add an agent" }).first()).toBeVisible();
    await setRole(page, "Viewer");
    await expect(page.getByRole("link", { name: "Start a run" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Add an agent" })).toHaveCount(0);
    await page.reload();
    await expect(page.getByRole("link", { name: "Clinic booking line" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Start a run" })).toHaveCount(0);
    await page.goto("/hecklers");
    await expect(page.getByRole("link", { name: "New heckler" })).toHaveCount(0);
    await page.goto("/settings");
    await expect(page.getByTestId("my-role")).toHaveText("Viewer");
    await expect(page.getByRole("button", { name: "Invite and manage" })).toHaveCount(0);
    await setRole(page, "Admin");
  });

  test("a tester is told to ask an admin when authorising", async ({ page }) => {
    await page.goto("/agents/new");
    await setRole(page, "Tester");
    await page.getByLabel("Agent name").fill("Front desk");
    await page.getByLabel("Phone number").fill("+1 415 555 0199");
    await page.getByLabel("What the agent does").fill("Books visits.");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByTestId("ask-admin")).toContainText("Ask an admin.");
    await expect(page.getByRole("button", { name: "Authorise" })).toBeDisabled();
    await setRole(page, "Admin");
  });

  test("the workspace switcher lists workspaces and can create an organisation", async ({ page }) => {
    await page.goto("/agents");
    const switcher = page.getByRole("button", { name: /^Workspace: Personal workspace/ });
    await switcher.click();
    await page.getByRole("menuitemradio", { name: /Acme Voice/ }).click();
    await expect(page.getByRole("button", { name: /^Workspace: Acme Voice/ })).toBeVisible();
    await page.getByRole("button", { name: /^Workspace: Acme Voice/ }).click();
    await page.getByRole("menuitem", { name: "Create organisation" }).click();
    await expect(page.getByRole("button", { name: /^Workspace: New organisation 2/ })).toBeVisible();
  });

  for (const theme of ["light", "dark"] as const) {
    test(`members in ${theme}: no axe violations, screenshot`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/settings");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await page.getByRole("button", { name: /^Workspace: Personal workspace/ }).click();
      await page.getByRole("menuitemradio", { name: /Acme Voice/ }).click();
      await expect(page.getByRole("table", { name: "Members" })).toBeVisible();
      await page.getByRole("button", { name: /^Workspace: Acme Voice/ }).click();
      await expect(page.getByRole("menu", { name: "Workspaces" })).toBeVisible();
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/members-${theme}.png`, fullPage: true });
    });
  }
});
