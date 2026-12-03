import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { CallDetail } from "@/components/calls/call-detail";
import { admissionMessage, NewRun } from "@/components/runs/new-run";
import { RunView } from "@/components/runs/run-view";
import { ApiError, API_URL } from "@/lib/api/client";
import * as fx from "@/lib/mocks/fixtures";
import { server } from "@/lib/mocks/server";

const push = vi.fn();
let search = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(search),
}));

function wrap(ui: React.ReactElement, qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return { qc, ...render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>) };
}

const CALL_ID = fx.CALL_SUMMARIES[0].id;

describe("run view live status", () => {
  it("moves from Judging to finished as the mocked stream replays", async () => {
    wrap(<RunView id={fx.RUN_ID} />);
    expect(await screen.findByText("Judging 4 of 5")).toBeInTheDocument();
    expect(await screen.findByText("Run finished", {}, { timeout: 5000 })).toBeInTheDocument();
    const row = screen.getByRole("row", { name: /Vague answers only/ });
    expect(within(row).getByText("Inconclusive")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel run" })).toBeNull();
  });

  it("offers Cancel run while live", async () => {
    wrap(<RunView id={fx.RUN_ID} />);
    expect(await screen.findByRole("button", { name: "Cancel run" })).toBeInTheDocument();
  });
});

describe("call detail", () => {
  it("Not a bug needs a reason before it saves", async () => {
    let patched = 0;
    server.use(
      http.patch(`${API_URL}/findings/:id`, async ({ request }) => {
        patched += 1;
        const b = (await request.json()) as { status: string; reason: string };
        return HttpResponse.json({ ...fx.FINDING, status: b.status, resolution_reason: b.reason });
      }),
    );
    wrap(<CallDetail callId={CALL_ID} />);
    const receipt = (await screen.findAllByTestId("receipt"))[0];
    await waitFor(() => expect(within(receipt).getByRole("button", { name: "Not a bug" })).toBeInTheDocument());
    fireEvent.click(within(receipt).getByRole("button", { name: "Not a bug" }));
    fireEvent.click(within(receipt).getByRole("button", { name: "Mark as not a bug" }));
    expect(within(receipt).getByText("A reason is required.")).toBeInTheDocument();
    expect(patched).toBe(0);
    fireEvent.change(within(receipt).getByLabelText(/Why isn't this a bug/), { target: { value: "Caller wanted 3 PM" } });
    fireEvent.click(within(receipt).getByRole("button", { name: "Mark as not a bug" }));
    expect(await within(receipt).findByText(/Marked not a bug: Caller wanted 3 PM/)).toBeInTheDocument();
    expect(patched).toBe(1);
  });

  it("Lock it refreshes findings and toasts a link to the locked test", async () => {
    let findingsFetches = 0;
    server.use(
      http.get(`${API_URL}/findings`, () => {
        findingsFetches += 1;
        return HttpResponse.json({ items: [fx.FINDING], next_cursor: null });
      }),
    );
    wrap(<CallDetail callId={CALL_ID} />);
    const receipt = (await screen.findAllByTestId("receipt"))[0];
    const lock = await within(receipt).findByRole("button", { name: "Lock it" });
    await waitFor(() => expect(findingsFetches).toBe(1));
    fireEvent.click(lock);
    const link = await screen.findByRole("link", { name: "Open locked tests" });
    expect(link).toHaveAttribute("href", "/locked");
    await waitFor(() => expect(findingsFetches).toBeGreaterThan(1));
    expect(within(receipt).getByRole("link", { name: "Locked test #14" })).toBeInTheDocument();
  });

  it("a waveform marker opens and highlights its receipt", async () => {
    wrap(<CallDetail callId={CALL_ID} />);
    await screen.findAllByTestId("receipt");
    fireEvent.click(screen.getByRole("tab", { name: "Audio" }));
    fireEvent.click(screen.getByRole("button", { name: /^Unverified/ }));
    await waitFor(() => expect(screen.getByRole("tab", { name: /Receipts/ })).toHaveAttribute("aria-selected", "true"));
    const open = document.querySelector(".rc.is-open");
    expect(open).not.toBeNull();
    expect(open).toHaveTextContent("texted you the confirmation");
  });

  it("clicking a transcript turn seeks the waveform", async () => {
    wrap(<CallDetail callId={CALL_ID} />);
    await screen.findAllByTestId("receipt");
    fireEvent.click(screen.getByRole("tab", { name: "Transcript" }));
    fireEvent.click(screen.getByRole("button", { name: "Seek audio to 01:42" }));
    expect(screen.getByRole("slider", { name: /Call audio/ })).toHaveAttribute("aria-valuetext", expect.stringContaining("01:42"));
  });
});

describe("new run", () => {
  it("shows the estimate from createRun", async () => {
    search = `gauntlet=${fx.GAUNTLET_ID}`;
    wrap(<NewRun />);
    expect(await screen.findByText("Estimated cost", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start run" })).toBeEnabled();
  });

  it("shows an admission refusal with its reason", async () => {
    search = `gauntlet=${fx.GAUNTLET_ID}`;
    server.use(
      http.post(`${API_URL}/runs`, () =>
        HttpResponse.json(fx.errorBody("plan_limit", "The run would exceed the workspace plan limit", { reason: "monthly_minute_limit" } as never), { status: 429 }),
      ),
    );
    wrap(<NewRun />);
    const alert = await screen.findByRole("alert", {}, { timeout: 3000 });
    expect(alert).toHaveTextContent("Plan limit reached");
    expect(alert).toHaveTextContent("monthly call minutes");
    expect(screen.getByRole("button", { name: "Start run" })).toBeDisabled();
  });

  it("maps admission codes to plain titles", () => {
    expect(admissionMessage(new ApiError(422, "budget_exceeded", "The estimate exceeds the run budget", { estimated_cost_cents: 900 })).body).toContain("$9.00");
    expect(admissionMessage(new ApiError(403, "not_authorised_number", "Attest first")).title).toBe("Not authorised");
  });
});
