import { expect, test } from "@playwright/test";

const RUN_ID = "run_00000000000000000000000128";
const CALL_ID = "call_00000000000000000000000001";
const GAUNTLET_ID = "gnt_00000000000000000000000001";

test.describe("responsive at 1024px", () => {
  for (const [name, path] of [
    ["run view", `/runs/${RUN_ID}`],
    ["call detail", `/runs/${RUN_ID}/calls/${CALL_ID}`],
    ["gauntlet editor", `/gauntlets/${GAUNTLET_ID}`],
    ["locked tests", "/locked"],
    ["settings", "/settings"],
  ] as const) {
    test(`${name} does not overflow horizontally`, async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.setViewportSize({ width: 1024, height: 768 });
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
      await expect(page.getByRole("status", { name: "Loading" })).toHaveCount(0);
      const over = await page.evaluate(() => {
        const vw = document.documentElement.clientWidth;
        const bad = [...document.querySelectorAll<HTMLElement>("main *")]
          .filter((el) => el.getBoundingClientRect().right > vw + 1 && !el.closest(".hk-table-wrap"))
          .slice(0, 5);
        return { page: document.documentElement.scrollWidth - vw, bad: bad.map((e) => `${e.tagName}.${e.className}`) };
      });
      expect(over).toEqual({ page: 0, bad: [] });
    });
  }
});
