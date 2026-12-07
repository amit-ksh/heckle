import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { LockedList } from "@/components/calls/locked-list";
import { GauntletEditor } from "@/components/gauntlets/gauntlet-editor";
import { ImportDetail } from "@/components/imports/import-detail";
import { NewImport } from "@/components/imports/new-import";
import { AlertsSection } from "@/components/settings/alerts";
import { ApiKeysSection } from "@/components/settings/api-keys";
import { RetentionSection } from "@/components/settings/retention";
import { API_URL } from "@/lib/api/client";
import { parseTranscript } from "@/lib/imports/parse";
import * as fx from "@/lib/mocks/fixtures";
import { setMockPlan } from "@/lib/mocks/plan";
import { setMockRole } from "@/lib/mocks/role";
import { server } from "@/lib/mocks/server";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/settings",
}));

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const feature403 = (feature: string, plan: string) =>
  HttpResponse.json(fx.errorBody("feature_required", "This feature is unavailable on your subscription", { feature, required_plan: plan, upgrade_url: "/pricing" } as never), { status: 403 });

describe("API keys and CI", () => {
  it("shows the secret once, then only the prefix", async () => {
    setMockPlan("team");
    wrap(<ApiKeysSection />);
    expect(await screen.findByText("GitHub Actions")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Create key" }));
    fireEvent.change(screen.getByLabelText("Key name"), { target: { value: "Release pipeline" } });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Create key" }));

    const secret = await screen.findByTestId("new-api-key");
    const key = secret.textContent ?? "";
    expect(key).toMatch(/^hk_live_[A-Za-z0-9]{32}$/);
    expect(screen.getByText(/only time the full key is shown/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy API key" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "I've saved it" }));
    await waitFor(() => expect(screen.queryByTestId("new-api-key")).toBeNull());
    expect(document.body.textContent).not.toContain(key);
    const rows = await screen.findAllByTestId("api-key");
    expect(rows[0]).toHaveTextContent("Release pipeline");
    expect(within(rows[0]).getByTestId("api-key-prefix")).toHaveTextContent(`${key.slice(0, 12)}…`);
  });

  it("asks before revoking, and a cancel changes nothing", async () => {
    setMockPlan("team");
    wrap(<ApiKeysSection />);
    await screen.findByText("GitHub Actions");
    fireEvent.click(screen.getByRole("button", { name: "Revoke GitHub Actions" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog).toHaveTextContent("Revoke GitHub Actions?");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getAllByTestId("api-key")[0]).toHaveAttribute("data-revoked", "false");

    fireEvent.click(screen.getByRole("button", { name: "Revoke GitHub Actions" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Revoke key" }));
    await waitFor(() => expect(screen.getAllByTestId("api-key")[0]).toHaveAttribute("data-revoked", "true"));
    expect(screen.queryByRole("button", { name: "Revoke GitHub Actions" })).toBeNull();
  });

  it("shows the Team upgrade when the plan lacks the CI gate, without calling the API", async () => {
    setMockPlan("pro");
    let called = false;
    server.use(
      http.get(`${API_URL}/workspace/api-keys`, () => {
        called = true;
        return HttpResponse.json([]);
      }),
    );
    wrap(<ApiKeysSection />);
    const prompt = await screen.findByTestId("upgrade-prompt");
    expect(prompt).toHaveTextContent("The CI gate needs Team");
    expect(within(prompt).getByRole("link", { name: "Upgrade to Team" })).toHaveAttribute("href", "/pricing");
    expect(screen.getByTestId("plan-badge-team")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create key" })).toBeNull();
    expect(called).toBe(false);
  });

  it("explains a feature_required 403 from the server", async () => {
    setMockPlan("team");
    server.use(http.get(`${API_URL}/workspace/api-keys`, () => feature403("ci_gate", "team")));
    wrap(<ApiKeysSection />);
    const prompt = await screen.findByTestId("upgrade-prompt");
    expect(prompt).toHaveAttribute("data-code", "feature_required");
    expect(prompt).toHaveTextContent("The CI gate needs Team");
  });

  it("is read-only for a tester and includes a copyable workflow", async () => {
    setMockPlan("team");
    setMockRole("tester");
    wrap(<ApiKeysSection />);
    await screen.findByText("GitHub Actions");
    expect(screen.getByRole("button", { name: "Create key" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Revoke GitHub Actions" })).toBeDisabled();
    expect(screen.getByText(/Only admins can create or revoke keys/)).toBeInTheDocument();
    const snippet = screen.getByLabelText("GitHub Action workflow");
    expect(snippet).toHaveTextContent("secrets.HECKLE_API_KEY");
    expect(screen.getByRole("button", { name: "Copy workflow GitHub Action workflow" })).toBeInTheDocument();
    expect(screen.getByTestId("ci-setup")).toHaveTextContent("fails the build when one regresses");
  });
});

describe("alerts", () => {
  it("gates on the Team plan and on a feature_required refusal", async () => {
    setMockPlan("free");
    const first = wrap(<AlertsSection />);
    expect(await screen.findByTestId("upgrade-prompt")).toHaveTextContent("Alerts needs Team");
    first.unmount();
    setMockPlan("team");
    server.use(http.get(`${API_URL}/workspace/alert-channels`, () => feature403("alerts", "team")));
    wrap(<AlertsSection />);
    expect(await screen.findByTestId("upgrade-prompt")).toHaveAttribute("data-code", "feature_required");
  });

  it("lists channels with a masked target and sends a test", async () => {
    setMockPlan("team");
    wrap(<AlertsSection />);
    const row = await screen.findByTestId("alert-channel");
    expect(row).toHaveTextContent("#voice-qa");
    expect(row).toHaveTextContent("hooks.slack.com/services/T000/B000/••••9xYz");
    expect(row).toHaveTextContent("A run has a failed call");
    fireEvent.click(within(row).getByRole("button", { name: "Send test to #voice-qa" }));
    expect(await within(row).findByText(/Test sent/)).toBeInTheDocument();
  });

  it("shows the API's message when a test fails", async () => {
    setMockPlan("team");
    server.use(http.post(`${API_URL}/workspace/alert-channels/:id/test`, () => HttpResponse.json(fx.errorBody("delivery_failed", "Slack answered 404. Check the URL."), { status: 502 })));
    wrap(<AlertsSection />);
    const row = await screen.findByTestId("alert-channel");
    fireEvent.click(within(row).getByRole("button", { name: "Send test to #voice-qa" }));
    expect(await within(row).findByRole("alert")).toHaveTextContent("Slack answered 404. Check the URL.");
    expect(within(row).queryByText(/Test sent/)).toBeNull();
  });

  it("creates a channel from the contract's events, and puts an SSRF error on the URL field", async () => {
    setMockPlan("team");
    wrap(<AlertsSection />);
    await screen.findByTestId("alert-channel");
    fireEvent.click(screen.getByRole("button", { name: "Add channel" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getAllByRole("checkbox").filter((c) => (c as HTMLInputElement).type === "checkbox")).toHaveLength(5);
    expect(within(dialog).getByLabelText("A CI check failed")).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Ops hook" } });
    fireEvent.change(within(dialog).getByLabelText(/Webhook URL/), { target: { value: "https://127.0.0.1/hook" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add channel" }));
    expect(await within(dialog).findByText("That address is on a private network, so Heckle can't send to it.")).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/Webhook URL/)).toHaveAttribute("aria-invalid", "true");

    fireEvent.change(within(dialog).getByLabelText(/Webhook URL/), { target: { value: "https://ops.example.com/hook" } });
    fireEvent.change(within(dialog).getByLabelText("Type"), { target: { value: "webhook" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add channel" }));
    // A generic webhook has a signing secret, shown once.
    expect(await screen.findByTestId("signing-secret")).toHaveTextContent("whsec_");
    fireEvent.click(screen.getByRole("button", { name: "I've saved it" }));
    await waitFor(() => expect(screen.getAllByTestId("alert-channel")).toHaveLength(2));
    expect(document.body.textContent).not.toContain("whsec_");
  });

  it("asks before deleting a channel", async () => {
    setMockPlan("team");
    wrap(<AlertsSection />);
    await screen.findByTestId("alert-channel");
    fireEvent.click(screen.getByRole("button", { name: "Delete #voice-qa" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete channel" }));
    await waitFor(() => expect(screen.queryByTestId("alert-channel")).toBeNull());
  });
});

describe("imports", () => {
  it("parses prefixed text and JSON turns", () => {
    expect(parseTranscript("Caller: hi\nthere\nAgent: hello").turns).toEqual([
      { speaker: "caller", text: "hi there" },
      { speaker: "agent", text: "hello" },
    ]);
    expect(parseTranscript('[{"speaker":"agent","text":"Hi","start_ms":0}]').turns).toEqual([{ speaker: "agent", text: "Hi", start_ms: 0 }]);
    expect(parseTranscript("just words").error).toMatch(/Caller:/);
    expect(parseTranscript('[{"speaker":"robot","text":"x"}]').error).toMatch(/Turn 1/);
    expect(parseTranscript("").error).toBeNull();
  });

  it("pastes, previews, submits, shows the redacted detail, then turns it into a scenario", async () => {
    push.mockClear();
    const form = wrap(<NewImport agentId={fx.AGENT_ID} />);
    const box = await screen.findByLabelText("Transcript");
    expect(screen.getByText(/Personal data is redacted before analysis/)).toBeInTheDocument();
    fireEvent.change(box, {
      target: { value: "Caller: Book me for Tuesday at 4 PM. My number is 415 555 0188.\nAgent: Done, Tuesday at 3 PM. I will email sam@example.com." },
    });
    const preview = screen.getByTestId("import-preview");
    const turns = within(preview).getAllByRole("listitem");
    expect(turns).toHaveLength(2);
    expect(turns[0]).toHaveTextContent("Caller");
    expect(turns[1]).toHaveTextContent("Agent");

    fireEvent.click(screen.getByRole("button", { name: "Import call" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/imports/${fx.fixtureId("imp", 1)}`));

    form.unmount();
    wrap(<ImportDetail id={fx.fixtureId("imp", 1)} />);
    expect(await screen.findByTestId("import-judging")).toBeInTheDocument();
    expect(await screen.findByText("One claim doesn't match what the caller asked for.", {}, { timeout: 6000 })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Transcript" }));
    const chips = await screen.findAllByTestId("redaction");
    expect(chips.map((c) => c.textContent).sort()).toEqual(["[EMAIL]", "[PHONE]"]);
    expect(document.body.textContent).not.toContain("415 555 0188");
    expect(document.body.textContent).not.toContain("sam@example.com");

    fireEvent.click(screen.getByRole("button", { name: "Turn into scenario" }));
    const made = await screen.findByTestId("scenario-made");
    expect(within(made).getByRole("link", { name: "Open the gauntlet" })).toHaveAttribute("href", `/gauntlets/${fx.GAUNTLET_ID}`);
  }, 15_000);

  it("rejects text without speakers before submitting", async () => {
    wrap(<NewImport agentId={fx.AGENT_ID} />);
    fireEvent.change(await screen.findByLabelText("Transcript"), { target: { value: "no speakers here" } });
    expect(screen.getByRole("alert")).toHaveTextContent('Start each turn with "Caller:" or "Agent:"');
    expect(screen.getByRole("button", { name: "Import call" })).toBeDisabled();
  });
});

describe("data and retention", () => {
  it("confirms before shortening retention, and shows the plan limit", async () => {
    setMockPlan("team");
    wrap(<RetentionSection />);
    const input = await screen.findByLabelText(/Keep recordings and transcripts/);
    await waitFor(() => expect(input).toHaveValue(90));
    expect(screen.getByText("Team: up to 90 days")).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "30" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("older than 30 days will be deleted");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Shorten retention" }));
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(input).toHaveValue(30);
  });

  it("saves the redaction toggle without a confirmation, and refuses more than the plan keeps", async () => {
    setMockPlan("pro");
    wrap(<RetentionSection />);
    const input = await screen.findByLabelText(/Keep recordings and transcripts/);
    await waitFor(() => expect(input).toHaveValue(30));
    fireEvent.change(input, { target: { value: "60" } });
    expect(screen.getByText(/from 1 to 30/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.change(input, { target: { value: "30" } });
    fireEvent.click(screen.getByLabelText(/Redact personal data in report cards/));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("is read-only for a tester", async () => {
    setMockRole("tester");
    wrap(<RetentionSection />);
    const input = await screen.findByLabelText(/Keep recordings and transcripts/);
    expect(input).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });
});

describe("locked tests", () => {
  it("deletes a locked test after a confirmation", async () => {
    await fetch(`${API_URL}/findings/${fx.FINDING_ID}/lock`, { method: "POST" });
    wrap(<LockedList />);
    const row = await screen.findByTestId("locked-test");
    fireEvent.click(within(row).getByRole("button", { name: /Delete locked test/ }));
    const dialog = screen.getByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.getByTestId("locked-test")).toBeInTheDocument();
    fireEvent.click(within(row).getByRole("button", { name: /Delete locked test/ }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete locked test" }));
    expect(await screen.findByText("No locked tests yet")).toBeInTheDocument();
  });
});

describe("generation errors", () => {
  it("shows the gauntlet's generation_error in an error callout with Try again", async () => {
    server.use(
      http.get(`${API_URL}/gauntlets/:id`, () =>
        HttpResponse.json({ ...fx.GAUNTLET, scenarios: [], generation_status: "failed", generation_error: "The model's answer didn't match the scenario format. Try again." }),
      ),
    );
    wrap(<GauntletEditor id={fx.GAUNTLET_ID} />);
    const box = await screen.findByTestId("gauntlet-failed");
    expect(within(box).getByTestId("generation-error")).toHaveTextContent("The model's answer didn't match the scenario format. Try again.");
    expect(within(box).getByRole("alert")).toBeInTheDocument();
    expect(within(box).getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByText(/Something went wrong/)).toBeNull();
  });

  it("shows a failed regeneration's reason with Try again", async () => {
    server.use(
      http.get(`${API_URL}/scenarios/:id/regenerate/:job_id`, ({ params }) =>
        HttpResponse.json({ job_id: params.job_id, status: "failed", scenario: null, generation_error: "The provider was busy. Try again in a minute." }),
      ),
    );
    wrap(<GauntletEditor id={fx.GAUNTLET_ID} />);
    await screen.findAllByTestId("scenario-card");
    fireEvent.click(screen.getByRole("button", { name: "Regenerate scenario 1" }));
    const err = await screen.findByTestId("regenerate-error");
    expect(err).toHaveTextContent("The provider was busy. Try again in a minute.");
    expect(within(err).getByRole("button", { name: "Try again" })).toBeEnabled();
  });
});
