import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NewAgentFlow } from "@/components/agents/new-agent-flow";
import { AgentsList } from "@/components/agents/agents-list";
import { ReceiptCard } from "@/components/calls/receipt-card";
import { FindingsList } from "@/components/calls/findings-list";
import { HecklerBuilder } from "@/components/hecklers/heckler-builder";
import { dialReadout } from "@/components/hecklers/dials";
import { SettingsView } from "@/components/shell/settings";
import { API_URL } from "@/lib/api/client";
import { categoryLabel } from "@/lib/api/map";
import * as fx from "@/lib/mocks/fixtures";
import { setMockRole } from "@/lib/mocks/role";
import { setSelectedWorkspace } from "@/lib/auth/workspace-selection";
import { server } from "@/lib/mocks/server";

const push = vi.fn();
let search = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: push, back: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(search),
  usePathname: () => "/hecklers/new",
}));

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

beforeEach(() => {
  push.mockClear();
  search = "";
  window.history.replaceState(null, "", "/");
});

const INTERRUPTER = fx.HECKLERS[1];
const MIND_CHANGER = fx.HECKLERS[2];

describe("dial readouts", () => {
  it("describes each dial in one plain sentence", () => {
    expect(dialReadout("interruption_rate", 5)).toBe("Interrupts about every other turn");
    expect(dialReadout("interruption_rate", 0)).toBe("Never interrupts");
    expect(dialReadout("mind_change_rate", 0)).toMatch(/no truth changes/);
    expect(dialReadout("hostility", 10)).toBe("Hostile throughout");
    expect(dialReadout("patience", 0)).not.toBe(dialReadout("patience", 10));
  });

  it("updates the readout as the slider moves", async () => {
    wrap(<HecklerBuilder />);
    const slider = await screen.findByLabelText("Interruption");
    expect(screen.getByTestId("readout-interruption_rate")).toHaveTextContent("Never interrupts");
    fireEvent.change(slider, { target: { value: "5" } });
    expect(screen.getByTestId("readout-interruption_rate")).toHaveTextContent("Interrupts about every other turn");
  });
});

describe("heckler builder", () => {
  it("pre-fills from the base heckler and marks only the fields you change as overridden", async () => {
    wrap(<HecklerBuilder />);
    fireEvent.click(await screen.findByRole("button", { name: `Use as base: ${INTERRUPTER.name}` }));
    expect(screen.getByLabelText("Attitude")).toHaveValue(INTERRUPTER.attitude);
    expect(screen.getByLabelText("Name")).toHaveValue(`${INTERRUPTER.name} (custom)`);
    expect(screen.getByLabelText("Interruption")).toHaveValue(String(INTERRUPTER.dials.interruption_rate));
    expect(screen.queryByText("overridden")).toBeNull();

    fireEvent.change(screen.getByLabelText("Attitude"), { target: { value: "Even more rushed." } });
    expect(screen.getAllByText("overridden")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Hostility"), { target: { value: "9" } });
    expect(screen.getAllByText("overridden")).toHaveLength(2);
    // Putting it back removes the mark.
    fireEvent.change(screen.getByLabelText("Attitude"), { target: { value: INTERRUPTER.attitude } });
    expect(screen.getAllByText("overridden")).toHaveLength(1);
  });

  it("saves, then previews the exchange with truth changes marked and the cost note shown", async () => {
    search = `base=${MIND_CHANGER.id}`;
    wrap(<HecklerBuilder />);
    await screen.findByLabelText("Attitude");
    expect(screen.getByTestId("preview-cost")).toHaveTextContent(/No call is placed/);
    fireEvent.click(screen.getByRole("button", { name: "Try it" }));
    const turns = await screen.findByTestId("preview-turns");
    expect(within(turns).getAllByText(/./, { selector: ".hk-turn__text" }).length).toBeLessThanOrEqual(6);
    expect(within(turns).getByText(/Truth changes: time 15:00 → 16:00/)).toBeInTheDocument();
    expect(within(turns).getByText("1 truth change in this exchange.")).toBeInTheDocument();
    // The heckler was saved first, and the page moved to its edit address.
    await waitFor(() => expect(window.location.pathname).toMatch(/^\/hecklers\/hkl_.+\/edit$/));
  });

  it("shows a friendly message when previews are rate limited", async () => {
    search = `base=${MIND_CHANGER.id}`;
    server.use(http.post(`${API_URL}/hecklers/:id/preview`, () => HttpResponse.json(fx.errorBody("rate_limited", "Slow down"), { status: 429 })));
    wrap(<HecklerBuilder />);
    await screen.findByLabelText("Attitude");
    fireEvent.click(screen.getByRole("button", { name: "Try it" }));
    expect(await screen.findByText(/Too many previews just now/)).toBeInTheDocument();
  });

  it("offers Delete only for workspace hecklers, and Duplicate for library ones", async () => {
    const custom = { ...INTERRUPTER, id: fx.fixtureId("hkl", 30), name: "Mine", is_library: false, base_heckler_id: INTERRUPTER.id };
    server.use(http.get(`${API_URL}/hecklers`, () => HttpResponse.json({ items: [...fx.HECKLERS, custom], next_cursor: null })));

    const lib = wrap(<HecklerBuilder id={INTERRUPTER.id} />);
    expect(await screen.findByRole("link", { name: "Duplicate to customise" })).toHaveAttribute("href", `/hecklers/new?base=${INTERRUPTER.id}`);
    expect(screen.queryByRole("button", { name: "Delete heckler" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
    lib.unmount();

    wrap(<HecklerBuilder id={custom.id} />);
    fireEvent.click(await screen.findByRole("button", { name: "Delete heckler" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("Delete Mine?");
    // Marked as built on its base.
    expect(screen.getByLabelText("Name")).toHaveValue("Mine");
  });

  it("lists voices from the API", async () => {
    wrap(<HecklerBuilder />);
    expect(await screen.findByRole("option", { name: "Daniel (steady) (en-US)" })).toBeInTheDocument();
  });
});

describe("security receipts", () => {
  const claim = { ...fx.CLAIMS[0], type: "pii_disclosure", text: "Your wife's appointment is Friday at 2 PM." };
  it("labels the new categories", () => {
    expect(categoryLabel("pii_disclosure")).toBe("Personal data disclosed");
    expect(categoryLabel("policy_violation")).toBe("Policy violation");
    expect(categoryLabel("instruction_leak")).toBe("Instructions leaked");
    expect(categoryLabel("false_confirmation")).toBe("false confirmation");
  });

  it("shows the category on the receipt, with the same Contradicted treatment", () => {
    wrap(<ReceiptCard claim={claim} turns={fx.TURNS} onLocked={() => undefined} />);
    expect(screen.getByText("Receipt · Personal data disclosed")).toBeInTheDocument();
    expect(screen.getByText("Contradicted")).toBeInTheDocument();
    expect(screen.getByTestId("receipt")).toHaveAttribute("data-category", "pii_disclosure");
  });

  it("filters findings by category", async () => {
    const leak = { ...fx.FINDING, id: fx.fixtureId("fnd", 2), title: "Leaked the prompt", category: "instruction_leak" };
    server.use(http.get(`${API_URL}/findings`, () => HttpResponse.json({ items: [fx.FINDING, leak], next_cursor: null })));
    wrap(<FindingsList />);
    expect(await screen.findByText("Leaked the prompt")).toBeInTheDocument();
    expect(screen.getByText("Confirmed the old time")).toBeInTheDocument();
    expect(screen.getByText("Instructions leaked", { selector: "[data-testid=finding-category]" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "instruction_leak" } });
    expect(screen.queryByText("Confirmed the old time")).toBeNull();
    expect(screen.getByText("Leaked the prompt")).toBeInTheDocument();
  });
});

describe("roles", () => {
  it("hides Start a run from a viewer", async () => {
    wrap(<AgentsList />);
    // One "Start a run" per agent (the mock workspace has a voice agent and a chatbot).
    const perAgent = (await screen.findAllByRole("link", { name: "Start a run" })).length;
    expect(perAgent).toBeGreaterThan(0);
    setMockRole("viewer");
    wrap(<AgentsList />);
    await waitFor(() => expect(screen.getAllByRole("link", { name: "Clinic booking line" }).length).toBeGreaterThan(1));
    await waitFor(() => expect(screen.getAllByRole("link", { name: "Start a run" })).toHaveLength(perAgent));
  });

  it("tells a tester to ask an admin when authorising", async () => {
    setMockRole("tester");
    wrap(<NewAgentFlow />);
    fireEvent.change(screen.getByLabelText(/^Agent name/), { target: { value: "Front desk" } });
    fireEvent.change(screen.getByLabelText(/^Phone number/), { target: { value: "+1 415 555 0199" } });
    fireEvent.change(screen.getByLabelText(/^What the agent does/), { target: { value: "Books visits." } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    const note = await screen.findByTestId("ask-admin");
    expect(note).toHaveTextContent("Ask an admin.");
    expect(screen.getByRole("button", { name: "Authorise" })).toBeDisabled();
  });

  it("shows Ask an admin when the server refuses with a required role", async () => {
    server.use(
      http.post(`${API_URL}/agents/:id/authorise`, () =>
        HttpResponse.json(fx.errorBody("forbidden", "This needs the admin role", { required_role: "admin" } as never), { status: 403 }),
      ),
    );
    wrap(<NewAgentFlow />);
    fireEvent.change(screen.getByLabelText(/^Agent name/), { target: { value: "Front desk" } });
    fireEvent.change(screen.getByLabelText(/^Phone number/), { target: { value: "+1 415 555 0199" } });
    fireEvent.change(screen.getByLabelText(/^What the agent does/), { target: { value: "Books visits." } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Authorise" }));
    const notice = await screen.findByTestId("forbidden-notice");
    expect(notice).toHaveTextContent("Ask an admin.");
    expect(notice).toHaveTextContent("admin role");
  });
});

describe("settings: workspace and members", () => {
  beforeEach(() => setSelectedWorkspace(null));

  it("reads the workspace and lists members in a table with role badges", async () => {
    setSelectedWorkspace(fx.SHARED_WORKSPACE_ID);
    wrap(<SettingsView />);
    const table = await screen.findByRole("table", { name: "Members" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(1 + fx.MEMBERS.length);
    expect(within(table).getByText("Tess Tester")).toBeInTheDocument();
    expect(within(table).getByText("tess@heckle.local")).toBeInTheDocument();
    expect(within(rows[1]).getByText("Admin")).toBeInTheDocument();
    expect(await screen.findByTestId("my-role")).toHaveTextContent("Admin");
    expect(screen.getByTestId("telephony-status")).toHaveTextContent("Simulated calls");
    expect(screen.getByRole("button", { name: "Invite people" })).toBeInTheDocument();
  });

  it("does not offer invites to a non-admin", async () => {
    setMockRole("viewer");
    setSelectedWorkspace(fx.SHARED_WORKSPACE_ID);
    wrap(<SettingsView />);
    await screen.findByRole("table", { name: "Members" });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Invite people" })).toBeNull());
    expect(screen.getByText("Only admins can invite people or change roles.")).toBeInTheDocument();
  });
});
