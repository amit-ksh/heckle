import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SHOTS = "test-results/screenshots";
const CHAT_AGENT_ID = "agt_00000000000000000000000050";
const CHAT_RUN_ID = "run_00000000000000000000000140";
const CHAT_CALL_ID = "call_00000000000000000000001401";

const axe = (page: Page) => new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
const summary = (r: Awaited<ReturnType<typeof axe>>) => r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);

/** The radio can be clicked before React has hydrated, so retry until the form has switched. */
async function pickChatbot(page: Page) {
  await expect(async () => {
    await page.getByRole("radio", { name: /Chatbot/ }).check();
    await expect(page.getByLabel("Phone number", { exact: true })).toHaveCount(0, { timeout: 1000 });
  }).toPass();
}

async function noOverflow(page: Page) {
  const over = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const bad = [...document.querySelectorAll<HTMLElement>("main *")]
      .filter((el) => el.getBoundingClientRect().right > vw + 1 && !el.closest(".hk-table-wrap"))
      .slice(0, 5);
    return { page: document.documentElement.scrollWidth - vw, bad: bad.map((e) => `${e.tagName}.${e.className}`) };
  });
  expect(over).toEqual({ page: 0, bad: [] });
}

test.describe("chatbots", () => {
  test("create a chatbot: point, authorise, send a test message, generate", async ({ page }) => {
    await page.goto("/agents/new");
    await expect(page.getByRole("radio", { name: /Voice agent/ })).toBeChecked();
    await pickChatbot(page);
    await page.getByLabel("Agent name").fill("Support bot");
    await page.getByLabel("Endpoint URL").fill("https://bot.example.com/chat");
    await page.getByLabel("What the agent does").fill("Answers questions for a dental clinic.");
    await page.getByLabel("Authorization header (optional)").fill("Bearer test-value");
    await expect(page.getByLabel("Authorization header (optional)")).toHaveAttribute("type", "password");
    await expect(page.getByLabel("Example request and reply")).toContainText("choices");
    await page.getByLabel("Format").selectOption("simple");
    await expect(page.getByLabel("Example request and reply")).toContainText('"reply"');
    await page.screenshot({ path: `${SHOTS}/f17-new-chatbot.png`, fullPage: true });
    await page.getByRole("button", { name: "Continue" }).click();
    // The key is cleared from the form once saved.
    await expect(page.getByLabel("Authorization header (optional)")).toHaveValue("");
    await expect(page.getByText("Who may authorise this endpoint?")).toBeVisible();
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Authorise" }).click();
    await page.getByRole("button", { name: "Send a test message" }).click();
    await expect(page.getByTestId("test-call-result")).toContainText("Replied", { timeout: 10_000 });
    await expect(page.getByRole("button", { name: "Generate a gauntlet" })).toBeVisible();
    expect(await page.evaluate(() => JSON.stringify({ ...localStorage }))).not.toContain("test-value");
  });

  test("try it yourself: type, get a reply, see an error, clear", async ({ page }) => {
    await page.goto(`/agents/${CHAT_AGENT_ID}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Clinic booking chatbot");
    await expect(page.getByText("bot.example.com").first()).toBeVisible();
    const box = page.getByLabel("Message");
    await box.fill("Hello");
    await box.press("Enter");
    const log = page.getByRole("log", { name: /Conversation with your chatbot/ });
    await expect(log).toContainText("canned reply");
    await expect(log).toContainText("reply time");
    await box.fill("line one");
    await box.press("Shift+Enter");
    await box.type("line two");
    await expect(box).toHaveValue("line one\nline two");
    await box.fill("/fail");
    await box.press("Enter");
    await expect(page.getByTestId("chat-error")).toContainText("Couldn't connect");
    await page.screenshot({ path: `${SHOTS}/f17-chat-panel.png`, fullPage: true });
    await page.getByRole("button", { name: "Clear" }).click();
    await expect(log).toContainText("No messages yet");
  });

  test("chat run page says conversation and has no audio", async ({ page }) => {
    await page.goto(`/runs/${CHAT_RUN_ID}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Clinic booking chatbot");
    await expect(page.getByRole("heading", { name: "Conversations" })).toBeVisible();
    await expect(page.getByText("Reply time p50")).toBeVisible();
    await expect(page.getByRole("tab", { name: "Audio" })).toHaveCount(0);
    await page.screenshot({ path: `${SHOTS}/f17-chat-run.png`, fullPage: true });
    await page.goto(`/runs/${CHAT_RUN_ID}/calls/${CHAT_CALL_ID}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.getByRole("tab", { name: "Transcript" }).click();
    await expect(page.getByText("I'd like to book an appointment")).toBeVisible();
    await expect(page.getByRole("button", { name: /Seek audio/ })).toHaveCount(0);
  });

  test("voice agent screens are unchanged: number shown, no chat panel", async ({ page }) => {
    await page.goto("/agents/agt_00000000000000000000000001");
    await expect(page.getByText("+14155550142").first()).toBeVisible();
    await expect(page.getByRole("log")).toHaveCount(0);
    await page.goto("/agents");
    await expect(page.getByText("Voice", { exact: true })).toBeVisible();
    await expect(page.getByText("Chatbot", { exact: true })).toBeVisible();
  });

  for (const theme of ["light", "dark"] as const) {
    for (const [name, path] of [
      ["new chatbot", "/agents/new"],
      ["chatbot page", `/agents/${CHAT_AGENT_ID}`],
      ["chat run", `/runs/${CHAT_RUN_ID}`],
      ["chat conversation", `/runs/${CHAT_RUN_ID}/calls/${CHAT_CALL_ID}`],
      ["agents list", "/agents"],
    ] as const) {
      test(`${name} has no axe violations in ${theme}`, async ({ page }) => {
        await page.emulateMedia({ reducedMotion: "reduce", colorScheme: theme });
        await page.goto(path);
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
        await expect(page.getByRole("status", { name: "Loading" })).toHaveCount(0);
        if (path === "/agents/new") {
          await pickChatbot(page);
          await page.getByLabel("Agent name").fill("x");
        }
        if (path === `/agents/${CHAT_AGENT_ID}`) {
          await page.getByLabel("Message").fill("Hello");
          await page.getByLabel("Message").press("Enter");
          await expect(page.getByRole("log")).toContainText("canned reply");
        }
        expect(summary(await axe(page))).toEqual([]);
        await page.screenshot({ path: `${SHOTS}/f17-${name.replace(/ /g, "-")}-${theme}.png`, fullPage: true });
      });
    }
  }

  test.describe("at 390px", () => {
    test.use({ viewport: { width: 390, height: 844 } });
    for (const [name, path] of [
      ["new chatbot", "/agents/new"],
      ["chatbot page", `/agents/${CHAT_AGENT_ID}`],
      ["chat run", `/runs/${CHAT_RUN_ID}`],
      ["chat conversation", `/runs/${CHAT_RUN_ID}/calls/${CHAT_CALL_ID}`],
      ["agents list", "/agents"],
    ] as const) {
      test(`${name} does not overflow horizontally`, async ({ page }) => {
        await page.emulateMedia({ reducedMotion: "reduce" });
        await page.goto(path);
        if (path === "/agents/new") await pickChatbot(page);
        await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
        await expect(page.getByRole("status", { name: "Loading" })).toHaveCount(0);
        await noOverflow(page);
        await page.screenshot({ path: `${SHOTS}/f17-${name.replace(/ /g, "-")}-390.png`, fullPage: true });
      });
    }
  });
});
