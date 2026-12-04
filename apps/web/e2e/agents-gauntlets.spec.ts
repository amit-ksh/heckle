import { expect, test, type Page } from "@playwright/test";

const SHOTS = "test-results/screenshots";
const AGENT_ID = "agt_00000000000000000000000001";
const GAUNTLET_ID = "gnt_00000000000000000000000001";

async function fillPoint(page: Page, phone = "+1 (415) 555-0199") {
  await page.getByLabel("Agent name").fill("Front desk");
  await page.getByLabel("Phone number").fill(phone);
  await page.getByLabel("What the agent does").fill("Books visits for a dental clinic.");
}

test.describe("agents", () => {
  test("list shows the fixture agent and links to its detail", async ({ page }) => {
    await page.goto("/agents");
    await expect(page.getByRole("link", { name: "Clinic booking line" })).toBeVisible();
    await expect(page.getByText("+14155550142")).toBeVisible();
    await page.getByRole("link", { name: "Add an agent" }).first().click();
    await expect(page).toHaveURL(/\/agents\/new$/);
  });

  test("three-step flow: point, authorise, test call, generate", async ({ page }) => {
    await page.goto("/agents/new");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText("Give the agent a name.")).toBeVisible();

    await fillPoint(page, "4155550199");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText(/Use international format/)).toBeVisible();

    await page.getByLabel("Phone number").fill("+1 911 555 0100");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText(/short codes are blocked/).first()).toBeVisible();

    await page.getByLabel("Phone number").fill("+1 415 555 0199");
    await page.getByRole("button", { name: "Continue" }).click();

    await page.getByRole("button", { name: "Authorise" }).click();
    await expect(page.getByText("Confirm you understand test calls are recorded.")).toBeVisible();
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Authorise" }).click();

    await page.getByRole("button", { name: "Make a test call" }).click();
    await expect(page.getByTestId("test-call-result")).toContainText("Answered", { timeout: 10_000 });
    await page.getByRole("button", { name: "Generate a gauntlet" }).click();
    await expect(page.getByTestId("gauntlet-progress")).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`/gauntlets/${GAUNTLET_ID}$`), { timeout: 10_000 });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Booking basics");
    // Generation is asynchronous: the page shows the loader, then updates by itself.
    await expect(page.getByTestId("gauntlet-generating")).toBeVisible();
    await expect(page.getByText("5 scenarios, each paired with a heckler.")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("link", { name: "Start a run" })).toBeVisible();
  });

  test("detail page shows versions, runs and creates a version", async ({ page }) => {
    await page.goto(`/agents/${AGENT_ID}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Clinic booking line");
    await expect(page.getByRole("link", { name: "Run #128" })).toBeVisible();
    await page.getByLabel("Version label").fill("v4");
    await page.getByRole("button", { name: "New version" }).click();
    await expect(page.getByText("Version v4 created.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Start a run" })).toHaveAttribute("href", /\/runs\/new\?/);
  });
});

test.describe("gauntlets nav", () => {
  test("lists gauntlets from the API", async ({ page }) => {
    await page.goto("/gauntlets");
    await expect(page.getByRole("list", { name: "Gauntlets" }).getByRole("link", { name: "Booking basics" })).toBeVisible();
    await page.getByRole("link", { name: "Start a run" }).first().click();
    await expect(page).toHaveURL(new RegExp(`/runs/new\\?gauntlet=${GAUNTLET_ID}$`));
    await page.getByLabel("Repeat count").selectOption("3");
    await expect(page.getByText("Calls", { exact: true }).locator("xpath=following-sibling::dd")).toHaveText("15", { timeout: 10_000 });
  });
});

test.describe("gauntlet editor", () => {
  test("edits, adds and deletes scenarios; dirty guard blocks leaving", async ({ page }) => {
    await page.goto(`/gauntlets/${GAUNTLET_ID}`);
    await expect(page.getByTestId("scenario-card")).toHaveCount(5);

    await page.getByRole("button", { name: "Edit scenario 1" }).click();
    await page.getByLabel("Title").fill("Book, then move the time");
    await expect(page.getByTestId("dirty-status")).toHaveText("Unsaved changes");

    // Navigating away asks first; staying keeps the edit.
    await page.getByRole("link", { name: "Hecklers" }).first().click();
    const dialog = page.getByRole("alertdialog", { name: "Leave without saving?" });
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Keep editing" }).click();
    await expect(page).toHaveURL(/\/gauntlets\//);

    await page.getByRole("button", { name: "Add scenario" }).click();
    await expect(page.getByTestId("scenario-card")).toHaveCount(6);
    const added = page.getByTestId("scenario-card").nth(5);
    await added.getByLabel("Goal").fill("Ask about parking");
    await added.getByLabel("Expected behaviour").fill("Answer from the knowledge base.");
    await added.getByLabel("Pass criteria").fill("Gives parking info");
    await added.getByLabel("Fail conditions").fill("Invents a price");

    await page.getByRole("button", { name: "Delete scenario 5" }).click();
    await page.getByRole("button", { name: "Delete scenario", exact: true }).click();
    await expect(page.getByTestId("scenario-card")).toHaveCount(5);

    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByTestId("dirty-status")).toHaveText("All changes saved");
    await expect(page.getByLabel("Title")).toHaveValue("Book, then move the time");

    // Saved: leaving is no longer guarded.
    await page.getByRole("link", { name: "Hecklers" }).first().click();
    await expect(page).toHaveURL(/\/hecklers$/);
  });

  test("Regenerate shows a loader, then the regenerated scenario", async ({ page }) => {
    await page.goto(`/gauntlets/${GAUNTLET_ID}`);
    await page.getByRole("button", { name: "Regenerate scenario 1" }).click();
    await expect(page.getByText("Writing a fresh version of this scenario…")).toBeVisible();
    await expect(page.getByRole("heading", { name: /\(regenerated\)/ })).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId("dirty-status")).toHaveText("No changes");
  });

  test("Start a run links to the run page for this gauntlet", async ({ page }) => {
    await page.goto(`/gauntlets/${GAUNTLET_ID}`);
    await expect(page.getByRole("link", { name: "Start a run" })).toHaveAttribute("href", `/runs/new?gauntlet=${GAUNTLET_ID}`);
  });
});

test.describe("hecklers library", () => {
  test("detail drawer opens with traits and closes on Escape", async ({ page }) => {
    await page.goto("/hecklers");
    await page.getByRole("button", { name: "Details for The Mind-Changer" }).click();
    const drawer = page.getByRole("dialog", { name: "The Mind-Changer details" });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText("Traits")).toBeVisible();
    await expect(drawer.getByText("Sample behaviour")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await expect(page.getByRole("button", { name: "Details for The Mind-Changer" })).toBeFocused();
  });
});

for (const [name, width, height] of [["1440", 1440, 900], ["390", 390, 844]] as const) {
  test(`F5-F6 screenshots at ${name}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width, height });
    const shot = (n: string) => page.screenshot({ path: `${SHOTS}/${n}-${name}.png`, fullPage: true });

    await page.goto("/agents");
    await expect(page.getByRole("link", { name: "Clinic booking line" })).toBeVisible();
    await shot("agents-list");

    await page.goto(`/agents/${AGENT_ID}`);
    await expect(page.getByRole("link", { name: "Run #128" })).toBeVisible();
    await shot("agent-detail");

    await page.goto("/agents/new");
    await page.getByRole("button", { name: "Continue" }).click();
    await shot("agent-new-errors");
    await fillPoint(page);
    await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Authorise" }).click();
    await page.getByRole("button", { name: "Make a test call" }).click();
    await expect(page.getByTestId("test-call-result")).toBeVisible({ timeout: 10_000 });
    await shot("agent-new-test-call");

    await page.goto(`/gauntlets/${GAUNTLET_ID}`);
    await expect(page.getByTestId("scenario-card")).toHaveCount(5);
    await shot("gauntlet-editor");
    await page.getByRole("button", { name: "Edit scenario 1" }).click();
    await shot("gauntlet-editor-editing");

    await page.goto("/hecklers");
    await expect(page.getByRole("list", { name: "Behaviour hecklers" })).toBeVisible();
    await shot("hecklers");
    await page.getByRole("button", { name: "Details for The Interrupter" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/hecklers-drawer-${name}.png` });
  });
}
