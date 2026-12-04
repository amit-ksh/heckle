import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { API_URL } from "@/lib/api/client";
import { server } from "@/lib/mocks/server";
import * as fx from "@/lib/mocks/fixtures";
import { NewAgentFlow } from "@/components/agents/new-agent-flow";
import { AgentDetail } from "@/components/agents/agent-detail";
import { AgentsList } from "@/components/agents/agents-list";
import { GauntletEditor } from "@/components/gauntlets/gauntlet-editor";
import { HecklersLibrary } from "@/components/gauntlets/hecklers-library";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
}));

function renderWithClient(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

beforeEach(() => push.mockClear());

const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(typeof label === "string" ? new RegExp(`^${label}`) : label), { target: { value } });

describe("new agent flow", () => {
  it("validates E.164 and required fields inline", async () => {
    renderWithClient(<NewAgentFlow />);
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Give the agent a name.")).toBeInTheDocument();
    expect(screen.getByText("Enter the agent's phone number.")).toBeInTheDocument();

    type("Agent name", "Front desk");
    type("Phone number", "4155550142");
    type("What the agent does", "Books visits.");
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText(/Use international format/)).toBeInTheDocument();
    // Step 2 stays locked.
    expect(screen.getByText("Finish step 001 first.")).toBeInTheDocument();
  });

  it("shows the contract's blocked_number error inline", async () => {
    renderWithClient(<NewAgentFlow />);
    type("Agent name", "Emergency line");
    type("Phone number", "+1 911 555 0100");
    type("What the agent does", "Nothing.");
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findAllByText(/premium-rate numbers and short codes are blocked/)).not.toHaveLength(0);
    expect(screen.getByText("Finish step 001 first.")).toBeInTheDocument();
  });

  it("walks point, authorise and test call on the mocks, then generates a gauntlet", async () => {
    renderWithClient(<NewAgentFlow />);
    type("Agent name", "Front desk");
    type("Phone number", "+1 (415) 555-0199");
    type("What the agent does", "Books visits.");
    expect(screen.getByLabelText("Language")).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    const authorise = await screen.findByRole("button", { name: "Authorise" });
    // Permission needs a grantor; the acknowledgement is required.
    fireEvent.click(screen.getByLabelText(/written permission/));
    fireEvent.click(authorise);
    expect(await screen.findByText("Say who gave you permission to test this number.")).toBeInTheDocument();
    expect(screen.getByText("Confirm you understand test calls are recorded.")).toBeInTheDocument();
    type("Who granted permission?", "Sam Rivera, Head of Support");
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(authorise);

    fireEvent.click(await screen.findByRole("button", { name: "Make a test call" }));
    expect(await screen.findByText(/Calling/)).toBeInTheDocument();
    const result = await screen.findByTestId("test-call-result", {}, { timeout: 5000 });
    expect(within(result).getByText("Answered")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Generate a gauntlet" }));
    expect(await screen.findByTestId("gauntlet-progress")).toBeInTheDocument();
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/gauntlets/${fx.GAUNTLET_ID}`), { timeout: 4000 });
  });

  it("shows a not-authorised error from the test call", async () => {
    server.use(
      http.post(`${API_URL}/agents/:id/authorise`, async ({ params }) =>
        HttpResponse.json(fx.errorBody("not_authorised_number", "Verify ownership of this phone number"), { status: 403, headers: { "x-id": String(params.id) } }),
      ),
    );
    renderWithClient(<NewAgentFlow />);
    type("Agent name", "Front desk");
    type("Phone number", "+14155550199");
    type("What the agent does", "Books visits.");
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Authorise" }));
    const err = await screen.findByText("Verify ownership of this phone number");
    expect(err.closest("[data-error-code]")).toHaveAttribute("data-error-code", "not_authorised_number");
  });

  it("reports a call that was not answered as a connection problem", async () => {
    server.use(
      http.get(`${API_URL}/agents/:id/test-call/:call_id`, ({ params }) =>
        HttpResponse.json({ id: String(params.call_id), agent_id: String(params.id), status: "no_answer", answered: false }),
      ),
    );
    renderWithClient(<NewAgentFlow />);
    type("Agent name", "Front desk");
    type("Phone number", "+14155550199");
    type("What the agent does", "Books visits.");
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Authorise" }));
    fireEvent.click(await screen.findByRole("button", { name: "Make a test call" }));
    const result = await screen.findByTestId("test-call-result", {}, { timeout: 5000 });
    expect(within(result).getByText("Not answered")).toBeInTheDocument();
    expect(screen.getByText(/not an agent failure/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate a gauntlet anyway" })).toBeInTheDocument();
  });
});

describe("agents list and detail", () => {
  it("lists agents with number, version and actions; empty state offers Add an agent", async () => {
    renderWithClient(<AgentsList />);
    expect(await screen.findByRole("link", { name: "Clinic booking line" })).toHaveAttribute("href", `/agents/${fx.AGENT_ID}`);
    expect(screen.getByText("+14155550142")).toBeInTheDocument();
    expect(screen.getByText("v3")).toBeInTheDocument();

    server.use(http.get(`${API_URL}/agents`, () => HttpResponse.json({ items: [], next_cursor: null })));
    renderWithClient(<AgentsList />);
    expect(await screen.findByRole("link", { name: "Add an agent" })).toHaveAttribute("href", "/agents/new");
  });

  it("detail shows versions and creates a new version", async () => {
    renderWithClient(<AgentDetail id={fx.AGENT_ID} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Clinic booking line" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Run #128" })).toBeInTheDocument();
    type("Version label", "v4-rc");
    fireEvent.click(screen.getByRole("button", { name: "New version" }));
    expect(await screen.findByText("Version v4-rc created.")).toBeInTheDocument();
  });
});

describe("gauntlet editor", () => {
  async function openEditor() {
    renderWithClient(<GauntletEditor id={fx.GAUNTLET_ID} />);
    return screen.findAllByTestId("scenario-card");
  }

  it("round-trips an edit, an added scenario and a confirmed delete", async () => {
    let cards = await openEditor();
    expect(cards).toHaveLength(5);
    expect(screen.getByTestId("dirty-status")).toHaveTextContent("No changes");

    // Edit
    fireEvent.click(screen.getByRole("button", { name: "Edit scenario 1" }));
    type("Title", "Book, then move the time");
    expect(screen.getByTestId("dirty-status")).toHaveTextContent("Unsaved changes");

    // Add
    fireEvent.click(screen.getByRole("button", { name: "Add scenario" }));
    cards = screen.getAllByTestId("scenario-card");
    expect(cards).toHaveLength(6);
    // Validation blocks saving an empty scenario.
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Fix the highlighted scenarios before saving.")).toBeInTheDocument();
    const added = within(screen.getAllByTestId("scenario-card")[5]);
    fireEvent.change(added.getByLabelText("Goal"), { target: { value: "Ask about parking" } });
    fireEvent.change(added.getByLabelText("Expected behaviour"), { target: { value: "Answer from the knowledge base." } });
    fireEvent.change(added.getByLabelText("Pass criteria"), { target: { value: "Gives the parking info" } });
    fireEvent.change(added.getByLabelText("Fail conditions"), { target: { value: "Invents a price" } });

    // Delete with confirm (cancel first)
    fireEvent.click(screen.getByRole("button", { name: "Delete scenario 5" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getAllByTestId("scenario-card")).toHaveLength(6);
    fireEvent.click(screen.getByRole("button", { name: "Delete scenario 5" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete scenario" }));
    expect(screen.getAllByTestId("scenario-card")).toHaveLength(5);

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.getByTestId("dirty-status")).toHaveTextContent("All changes saved"));

    // A fresh mount reads the persisted state back from the (mock) API.
    document.body.innerHTML = "";
    const again = await openEditor();
    expect(again).toHaveLength(5);
    expect(screen.getByText("Book, then move the time")).toBeInTheDocument();
    expect(screen.getByText("Ask about parking")).toBeInTheDocument();
    expect(screen.queryByText("Change the subject")).not.toBeInTheDocument();
  });

  it("guards navigation while dirty", async () => {
    await openEditor();
    const link = screen.getByRole("link", { name: "Start a run" });
    expect(link).toHaveAttribute("href", `/runs/new?gauntlet=${fx.GAUNTLET_ID}`);
    // Clean: no guard.
    link.addEventListener("click", (e) => e.preventDefault());
    fireEvent.click(link);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Edit scenario 1" }));
    type("Title", "Changed");
    fireEvent.click(link);
    const dialog = await screen.findByRole("alertdialog", { name: "Leave without saving?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep editing" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();

    fireEvent.click(link);
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Leave and discard" }));
    expect(push).toHaveBeenCalledWith(`/runs/new?gauntlet=${fx.GAUNTLET_ID}`);
  });

  it("registers a beforeunload guard only while dirty", async () => {
    await openEditor();
    const clean = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(clean);
    expect(clean.defaultPrevented).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Edit scenario 1" }));
    type("Title", "Changed");
    const dirty = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(dirty);
    expect(dirty.defaultPrevented).toBe(true);
  });

  it("shows an error state with retry when the gauntlet fails to load", async () => {
    server.use(http.get(`${API_URL}/gauntlets/:id`, () => HttpResponse.json(fx.errorBody("not_found", "Gauntlet not found"), { status: 404 })));
    renderWithClient(<GauntletEditor id="gnt_missing" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Gauntlet not found");
  });
});

describe("hecklers library", () => {
  it("opens a detail drawer with traits, what it tests and sample behaviour", async () => {
    renderWithClient(<HecklersLibrary />);
    const behaviour = await screen.findByRole("list", { name: "Behaviour hecklers" });
    expect(within(behaviour).getAllByRole("listitem")).toHaveLength(7);
    expect(within(screen.getByRole("list", { name: "Security hecklers" })).getAllByRole("listitem")).toHaveLength(4);
    fireEvent.click(screen.getByRole("button", { name: "Details for The Interrupter" }));
    const drawer = await screen.findByRole("dialog", { name: "The Interrupter details" });
    expect(within(drawer).getByText("Barge-in, overlapping speech, and impatience.")).toBeInTheDocument();
    expect(within(drawer).getByText("Pace")).toBeInTheDocument();
    expect(within(drawer).getByText(/Interrupt a long response/)).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});
