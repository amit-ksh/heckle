import { createClient } from "@aws-amplifygen3/backend-client-js";
import { expect, test, type Page } from "@playwright/test";

/** Clerk test emails (`+clerk_test`) never send mail; the verification code is always 424242. */
const CODE = "424242";
const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

const AMPLIFY_URL = process.env.AMPLIFY_BACKEND_URL ?? "";
const AMPLIFY_KEY = process.env.AMPLIFY_BACKEND_PUBLISHABLE_KEY ?? "";
const API_URL = (process.env.E2E_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const PASSWORD = "Heckle-live-e2e-1!";

/** Node-side client for the Amplify auth API: creates the user and mints API tokens for dev-only calls. */
const backend = createClient(AMPLIFY_URL, AMPLIFY_KEY);

/** Creates a fresh user through the Amplify auth API, then signs in through the real UI. */
async function signUp(page: Page) {
  const email = `heckle-live-${Date.now()}@example.com`;
  const created = await backend.auth.signUp.email({ email, password: PASSWORD, name: "Live Smoke" });
  expect(created.error, created.error?.message).toBeNull();
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/runs/);
  // Sign the Node client in as the same user for apiAs().
  const signedIn = await backend.auth.signIn.email({ email, password: PASSWORD });
  expect(signedIn.error, signedIn.error?.message).toBeNull();
}

/** Calls the API as the signed-in user (dev-only endpoints such as `simulated_agent_bug` included). */
async function apiAs(_page: Page, method: string, path: string, body?: unknown) {
  const { data } = await backend.auth.getSession();
  const res = await fetch(`${API_URL}${path}`, {
    method,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${data.session?.access_token ?? ""}` },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, json: await res.json().catch(() => null) };
}

test("sign up, create an agent, generate, run, open a contradicted receipt and lock it", async ({ page }) => {
  await signUp(page);

  // Agent: point, authorise, test call.
  await page.goto("/agents/new");
  await page.getByLabel("Agent name").fill("Live smoke agent");
  await page.getByLabel("Phone number").fill("+1 415 555 0142");
  await page.getByLabel("What the agent does").fill("Books visits for a dental clinic.");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Authorise" }).click();

  await page.getByRole("button", { name: "Make a test call" }).click();
  await expect(page.getByTestId("test-call-result")).toContainText("Answered", { timeout: 90_000 });

  // Make the simulated agent contradict itself so the run has a contradicted receipt (dev only).
  const agents = await apiAs(page, "GET", "/agents");
  const agentId = (agents.json as { items: { id: string; name: string }[] }).items.find((a) => a.name === "Live smoke agent")?.id;
  expect(agentId).toBeTruthy();
  const patched = await apiAs(page, "PATCH", `/agents/${agentId}`, { simulated_agent_bug: true });
  expect(patched.status).toBe(200);

  // Gauntlet generation is asynchronous: wait for it to be ready.
  await page.getByRole("button", { name: "Generate a gauntlet" }).click();
  await expect(page).toHaveURL(/\/gauntlets\//, { timeout: 30_000 });
  await expect(page.getByText(/\d+ scenarios?, each paired with a heckler/)).toBeVisible({ timeout: 120_000 });

  // Run it and wait for the run to finish.
  await page.getByRole("link", { name: "Start a run" }).click();
  await expect(page.getByText("Estimated cost")).toBeVisible();
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page).toHaveURL(/\/runs\/[^/]+$/);
  await expect(page.getByText("Run finished")).toBeVisible({ timeout: 8 * 60_000 });

  // Open a call with a contradicted receipt and lock it.
  await page.getByRole("tab", { name: /^Failed/ }).click();
  await page.getByRole("row").nth(1).click();
  const receipt = page.getByTestId("receipt").filter({ hasText: "Contradicted" }).first();
  await expect(receipt).toBeVisible({ timeout: 30_000 });
  await receipt.getByRole("button", { name: "Lock it" }).click();
  const toast = page.getByRole("status").filter({ hasText: /Locked as test/ });
  await expect(toast).toBeVisible();
  await toast.getByRole("link", { name: "Open locked tests" }).click();
  await expect(page).toHaveURL(/\/locked$/);
  await expect(page.getByRole("list", { name: "Locked tests" })).toBeVisible();
});
