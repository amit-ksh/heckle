import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("home loads", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Get heckled");
  await expect(page.locator("html")).toHaveAttribute("data-theme", /light|dark/);
});

test("/ui loads with every component section", async ({ page }) => {
  await page.goto("/ui");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("components");
  await expect(page.locator("section.showcase__section")).toHaveCount(28);
});

for (const theme of ["light", "dark"] as const) {
  test(`/ui has no axe violations (${theme})`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.addInitScript((t) => localStorage.setItem("heckle-theme", t), theme);
    await page.goto("/ui");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
  });
}

test("theme switch persists across reload", async ({ page }) => {
  await page.goto("/ui");
  await page.getByRole("tab", { name: "Stage" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});
