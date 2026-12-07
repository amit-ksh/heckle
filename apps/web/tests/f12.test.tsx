import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ClaimHeckle } from "@/components/auth/claim-heckle";
import { GauntletEditor } from "@/components/gauntlets/gauntlet-editor";
import { GetHeckledFlow } from "@/components/public/get-heckled-flow";
import { NewRun } from "@/components/runs/new-run";
import { formatMs, runLabel } from "@/components/runs/format";
import { API_URL } from "@/lib/api/client";
import { qk } from "@/lib/api/hooks";
import * as fx from "@/lib/mocks/fixtures";
import { server } from "@/lib/mocks/server";

const push = vi.fn();
const replace = vi.fn();
let search = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace, back: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(search),
  usePathname: () => "/",
}));

function wrap(ui: React.ReactElement, qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return { qc, ...render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>) };
}

beforeEach(() => {
  push.mockClear();
  replace.mockClear();
  search = "";
});

const gauntlet = (over: Partial<typeof fx.GAUNTLET>) => ({ ...fx.GAUNTLET, ...over });

describe("formatting", () => {
  it("never shows 0.0 s for simulated single-digit-ms latency", () => {
    expect(formatMs(7)).toBe("<0.1 s");
    expect(formatMs(99)).toBe("<0.1 s");
    expect(formatMs(100)).toBe("0.1 s");
    expect(formatMs(1800)).toBe("1.8 s");
  });
  it("hides the run number when the backend has none", () => {
    expect(runLabel(128)).toBe("Run #128");
    expect(runLabel(null)).toBe("Run");
    expect(runLabel(undefined)).not.toContain("?");
  });
});

describe("asynchronous gauntlet generation", () => {
  it("polls a queued gauntlet and shows the scenarios once it is ready", async () => {
    const res = await fetch(`${API_URL}/agents/${fx.AGENT_ID}/gauntlets:generate`, { method: "POST", body: "{}", headers: { "Content-Type": "application/json" } });
    expect(((await res.json()) as { generation_status: string }).generation_status).toBe("queued");
    wrap(<GauntletEditor id={fx.GAUNTLET_ID} />);
    expect(await screen.findByText("Writing scenarios…")).toBeInTheDocument();
    expect(screen.queryByText("0 scenarios")).toBeNull();
    expect(await screen.findByText("5 scenarios, each paired with a heckler. Edit anything, then save.", {}, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Start a run/ })).toBeInTheDocument();
  }, 12_000);

  it("shows an error with Try again when generation failed, and no way to start a run", async () => {
    server.use(http.get(`${API_URL}/gauntlets/:id`, () => HttpResponse.json(gauntlet({ generation_status: "failed", scenarios: [] }))));
    wrap(<GauntletEditor id={fx.GAUNTLET_ID} />);
    const failed = await screen.findByTestId("gauntlet-failed");
    expect(within(failed).getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Start a run/ })).toBeNull();
  });

  it("new run waits on a queued gauntlet instead of showing a blank form", async () => {
    search = `gauntlet=${fx.GAUNTLET_ID}`;
    server.use(http.get(`${API_URL}/gauntlets/:id`, () => HttpResponse.json(gauntlet({ generation_status: "queued", scenarios: [] }))));
    wrap(<NewRun />);
    expect(await screen.findByTestId("gauntlet-generating")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start run" })).toBeNull();
  });

  it("new run explains a gauntlet with no scenarios and links to the editor", async () => {
    search = `gauntlet=${fx.GAUNTLET_ID}`;
    server.use(http.get(`${API_URL}/gauntlets/:id`, () => HttpResponse.json(gauntlet({ scenarios: [] }))));
    wrap(<NewRun />);
    expect(await screen.findByText("This gauntlet has no scenarios")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the gauntlet editor" })).toHaveAttribute("href", `/gauntlets/${fx.GAUNTLET_ID}`);
  });

  it("new run refetches a stale cached gauntlet and shows the scenario picker", async () => {
    search = `gauntlet=${fx.GAUNTLET_ID}`;
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 60_000 } } });
    qc.setQueryData(qk.gauntlet(fx.GAUNTLET_ID), gauntlet({ scenarios: [] }));
    wrap(<NewRun />, qc);
    expect(await screen.findByText("Scenarios (5 of 5)", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getAllByRole("checkbox")).toHaveLength(5);
  });
});

describe("public heckle retry", () => {
  it("Try again re-submits the same number", async () => {
    const numbers: string[] = [];
    server.events.on("request:start", ({ request }) => {
      if (request.url.endsWith("/public/heckle-me")) void request.clone().json().then((b: { phone_number: string }) => numbers.push(b.phone_number));
    });
    wrap(<GetHeckledFlow pollMs={20} />);
    fireEvent.change(screen.getByLabelText("Your agent's number"), { target: { value: "+1 415 555 0199" } });
    fireEvent.change(screen.getByLabelText(/^What does the agent do/), { target: { value: "Books visits." } });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Heckle my agent" }));
    // Each phase is a mocked network round trip; give them room on a busy machine instead of the 1 s default.
    const state = await screen.findByTestId("heckle-unreachable", {}, { timeout: 8000 });
    fireEvent.click(within(state).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(numbers).toHaveLength(2), { timeout: 8000 });
    expect(numbers[1]).toBe(numbers[0]);
    expect(await screen.findByTestId("heckle-unreachable", {}, { timeout: 8000 })).toBeInTheDocument();
    server.events.removeAllListeners();
  });
});

describe("claim after sign-up", () => {
  it("redeems the sign-up token and opens the claimed report", async () => {
    search = `claim=${fx.SIGNUP_TOKEN}&heckle=${fx.fixtureId("pub", 900)}`;
    wrap(<ClaimHeckle />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/runs/${fx.REPORT.run_id}`));
    expect(replace).toHaveBeenCalledTimes(1);
  });

  it("shows an error with a way back when the token is refused", async () => {
    search = `claim=wrong&heckle=${fx.fixtureId("pub", 900)}`;
    wrap(<ClaimHeckle />);
    expect(await screen.findByTestId("claim-error")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });
});
