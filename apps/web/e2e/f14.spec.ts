import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SHOTS = "test-results/screenshots";
const AGENT_ID = "agt_00000000000000000000000001";
const GAUNTLET_ID = "gnt_00000000000000000000000001";

async function setPlan(page: Page, plan: "Free" | "Pro" | "Team") {
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("group", { name: "Plan (dev only)" }).getByRole("menuitemradio", { name: plan }).click();
  await page.keyboard.press("Escape");
  // The sidebar meter names the plan the API now reports: wait for it so later checks see the new plan.
  await expect(page.getByTestId("usage-meter").first()).toContainText(plan);
}

async function axe(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
}

test.describe("pricing", () => {
  test("/pricing renders signed out with the three plans", async ({ page, context }) => {
    await context.addCookies([{ name: "heckle-mock-auth", value: "signed-out", url: "http://localhost:3100" }]);
    await page.goto("/pricing");
    await expect(page.getByRole("heading", { name: "Pay for the calls you heckle" })).toBeVisible();
    const table = page.getByTestId("pricing-table");
    await expect(table).toContainText("Free");
    await expect(table).toContainText("$0");
    await expect(table).toContainText("30 min per month");
    await expect(table).toContainText("$49");
    await expect(table).toContainText("300 min per month");
    await expect(table).toContainText("$99");
    await expect(table).toContainText("per month, plus $15 per seat");
    await expect(table).toContainText("1,000 min per month");
    await expect(table.getByRole("link", { name: "Choose Pro" })).toHaveAttribute("href", "/sign-up");
  });

  for (const theme of ["light", "dark"] as const) {
    test(`pricing in ${theme}: no axe violations, screenshot`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/pricing");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await expect(page.getByTestId("pricing-table")).toBeVisible();
      expect(await axe(page)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/pricing-${theme}.png`, fullPage: true });
    });
  }
});

test.describe("usage and billing", () => {
  test("the sidebar usage meter shows credits remaining", async ({ page }) => {
    await page.goto("/runs");
    const meter = page.getByTestId("usage-meter");
    await expect(meter).toHaveCount(1);
    await expect(meter.getByTestId("credits-remaining")).toContainText("216 of 300 min left");
    await expect(meter.getByRole("progressbar", { name: "Call credits used this month" })).toHaveAttribute("aria-valuenow", "84");
  });

  test("the plan switcher changes the plan, usage and features", async ({ page }) => {
    await page.goto("/settings");
    await expect(page.getByTestId("billing-plan")).toHaveText("Pro");
    await expect(page.getByTestId("feature-custom_hecklers")).toHaveAttribute("data-on", "true");
    await expect(page.getByTestId("feature-ci_gate")).toHaveAttribute("data-on", "false");
    await setPlan(page, "Team");
    await expect(page.getByTestId("billing-plan")).toHaveText("Team");
    await expect(page.getByTestId("feature-ci_gate")).toHaveAttribute("data-on", "true");
    await setPlan(page, "Free");
    await expect(page.getByTestId("billing-plan")).toHaveText("Free");
    await expect(page.getByTestId("usage-meter").first().getByTestId("credits-remaining")).toContainText("18 of 30 min left");
    await expect(page.getByTestId("feature-security_pack").getByTestId("plan-badge-pro")).toBeVisible();
    await expect(page.getByTestId("feature-alerts").getByTestId("plan-badge-team")).toBeVisible();
  });

  test("the in-app pricing table marks the current plan and offers Contact us for the rest", async ({ page }) => {
    await page.goto("/settings");
    const table = page.getByTestId("pricing-table");
    await expect(table.getByRole("button", { name: "Pro is your current plan" })).toBeDisabled();
    const team = table.getByRole("link", { name: "Contact us about Team" });
    await expect(team).toHaveAttribute("href", /^mailto:.+\?subject=Upgrade%20to%20Team$/);
    await expect(table.getByRole("link", { name: "Contact us about Free" })).toBeVisible();
    await expect(page.getByRole("button", { name: /checkout|subscribe/i })).toHaveCount(0);
  });

  for (const theme of ["light", "dark"] as const) {
    test(`settings billing in ${theme}: no axe violations, screenshot`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/settings");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await expect(page.getByTestId("billing-plan")).toHaveText("Pro");
      await expect(page.getByTestId("pricing-table")).toBeVisible();
      expect(await axe(page)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/settings-billing-${theme}.png`, fullPage: true });
    });
  }
});

test.describe("free plan gating", () => {
  test("the heckler builder shows an upgrade prompt and won't save", async ({ page }) => {
    await page.goto("/hecklers");
    await setPlan(page, "Free");
    await expect(page.getByTestId("plan-badge-pro")).toBeVisible();
    await page.getByRole("link", { name: "New heckler" }).click();
    const prompt = page.getByTestId("upgrade-prompt");
    await expect(prompt).toContainText("Custom hecklers needs Pro");
    await expect(prompt.getByRole("link", { name: "Upgrade to Pro" })).toHaveAttribute("href", "/pricing");
    await expect(page.getByRole("button", { name: "Save heckler" })).toBeDisabled();
    await expect(page.getByRole("button", { name: "Try it" })).toBeDisabled();
  });

  test("the security focus shows an upgrade prompt and won't generate", async ({ page }) => {
    await page.goto(`/agents/${AGENT_ID}`);
    await setPlan(page, "Free");
    const focus = page.getByLabel("Focus");
    await expect(page.getByTestId("upgrade-prompt")).toHaveCount(0);
    await focus.selectOption("security");
    const prompt = page.getByTestId("upgrade-prompt");
    await expect(prompt).toContainText("The security pack needs Pro");
    await expect(page.getByRole("button", { name: "Generate a gauntlet" })).toBeDisabled();
    await focus.selectOption("behaviour");
    await expect(page.getByTestId("upgrade-prompt")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Generate a gauntlet" })).toBeEnabled();
  });

  test("Pro and Team keep the builder and the security focus open", async ({ page }) => {
    await page.goto(`/agents/${AGENT_ID}`);
    await page.getByLabel("Focus").selectOption("security");
    await expect(page.getByTestId("upgrade-prompt")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Generate a gauntlet" })).toBeEnabled();
  });

  test("a feature_required refusal from the server shows the upgrade prompt where it happened", async ({ page }) => {
    // The page believes it is on Pro, but the server says no: the refusal is still explained.
    await page.goto(`/agents/${AGENT_ID}`);
    await page.getByLabel("Focus").selectOption("security");
    await page.evaluate(() => localStorage.setItem("heckle-mock-plan", "free"));
    await page.getByRole("button", { name: "Generate a gauntlet" }).click();
    const prompt = page.getByTestId("upgrade-prompt");
    await expect(prompt).toContainText("The security pack needs Pro");
    await expect(prompt).toHaveAttribute("data-code", "feature_required");
  });

  test("a second real agent hits the real_agent_limit prompt", async ({ page }) => {
    await page.goto("/agents/new");
    await setPlan(page, "Free");
    async function addAgent(phone: string) {
      await page.getByLabel("Agent name").fill("Front desk");
      await page.getByLabel("Phone number").fill(phone);
      await page.getByLabel("What the agent does").fill("Books visits for a dental clinic.");
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByRole("checkbox").check();
      await page.getByRole("button", { name: "Authorise" }).click();
    }
    await addAgent("+1 415 555 0188");
    await expect(page.getByTestId("upgrade-prompt")).toHaveCount(0);
    await expect(page.getByText("Authorised", { exact: true })).toBeVisible();
    // Client-side navigation keeps the mock state.
    await page.getByRole("link", { name: "Agents" }).first().click();
    await page.getByRole("link", { name: "Add an agent" }).first().click();
    await addAgent("+1 415 555 0177");
    const prompt = page.getByTestId("upgrade-prompt");
    await expect(prompt).toContainText("Real agent limit reached");
    await expect(prompt).toHaveAttribute("data-code", "real_agent_limit");
    await expect(prompt.getByRole("link", { name: "Upgrade for more agents" })).toHaveAttribute("href", "/pricing");
  });

  for (const theme of ["light", "dark"] as const) {
    test(`upgrade prompt in ${theme}: no axe violations, screenshot`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/hecklers/new");
      await setPlan(page, "Free");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await expect(page.getByTestId("upgrade-prompt")).toBeVisible();
      expect(await axe(page)).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/upgrade-prompt-${theme}.png`, fullPage: true });
    });
  }
});

test.describe("credits", () => {
  test("insufficient credits blocks Start run with the needed and remaining counts", async ({ page }) => {
    await page.goto(`/runs/new?gauntlet=${GAUNTLET_ID}`);
    await setPlan(page, "Free");
    // 5 scenarios x 1 repeat = 10 credits of the 18 left: fine.
    await expect(page.getByRole("button", { name: "Start run" })).toBeEnabled();
    await page.getByLabel("Repeat count").selectOption("2");
    const refusal = page.getByTestId("credits-refusal");
    await expect(refusal).toContainText("Not enough call credits");
    await expect(page.getByTestId("credits-needed")).toHaveText("20");
    await expect(page.getByTestId("credits-left")).toHaveText("18");
    await expect(refusal).toHaveAttribute("data-code", "insufficient_credits");
    await expect(refusal.getByRole("link", { name: "Get more credits" })).toHaveAttribute("href", "/pricing");
    await expect(page.getByRole("button", { name: "Start run" })).toBeDisabled();
  });

  test("a run that fits starts, and the meter drops", async ({ page }) => {
    await page.goto(`/runs/new?gauntlet=${GAUNTLET_ID}`);
    await expect(page.getByTestId("usage-meter").getByTestId("credits-remaining")).toContainText("216 of 300");
    await expect(page.getByRole("button", { name: "Start run" })).toBeEnabled();
    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page).toHaveURL(/\/runs\/run_/);
    await expect(page.getByTestId("usage-meter").getByTestId("credits-remaining")).toContainText("206 of 300");
  });
});
