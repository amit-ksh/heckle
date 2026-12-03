import { expect, test } from "@playwright/test";

const SHOTS = "test-results/screenshots";

test("landing loads with one h1 and metadata", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page).toHaveTitle("Heckle — Get heckled before your customers do");
  await expect(page.locator('meta[name="description"]')).toHaveAttribute("content", /voice agent/);
  await expect(page.locator("#claim-check")).toBeVisible();
});

test("CTA rejects 123 and accepts E.164", async ({ page }) => {
  await page.goto("/");
  const field = page.getByLabel("Your number");
  await field.fill("123");
  await page.getByRole("button", { name: "Call me" }).click();
  await expect(page.getByText(/full number with country code/)).toBeVisible();
  await field.fill("+1 415 555 0142");
  await page.getByRole("button", { name: "Call me" }).click();
  await expect(page).toHaveURL(/\/get-heckled\?number=%2B14155550142/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("claim tabs filter the list", async ({ page }) => {
  await page.goto("/");
  const items = page.getByTestId("claim-list").locator("li");
  await expect(items).toHaveCount(1);
  await page.getByRole("tab", { name: /Consistent/ }).click();
  await expect(items).toHaveCount(4);
  await page.getByRole("tab", { name: /Unverified/ }).click();
  await expect(items).toHaveCount(1);
  await expect(items.first()).toContainText("texted you");
});

test("mobile menu opens below 768px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Menu" }).click();
  await expect(page.getByRole("navigation", { name: "Menu" })).toBeVisible();
});

for (const [name, width, height] of [["1440", 1440, 900], ["1024", 1024, 768], ["768", 768, 1024], ["390", 390, 844]] as const) {
  test(`screenshot ${name} and no horizontal overflow`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    await page.screenshot({ path: `${SHOTS}/landing-${name}.png`, fullPage: true });
  });
}
