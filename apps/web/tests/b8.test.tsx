import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { AgentDetail } from "@/components/agents/agent-detail";
import { AgentsList } from "@/components/agents/agents-list";
import { CallDetail } from "@/components/calls/call-detail";
import { GauntletEditor } from "@/components/gauntlets/gauntlet-editor";
import { GauntletsList } from "@/components/gauntlets/gauntlets-list";
import { NewRun } from "@/components/runs/new-run";
import { RunView } from "@/components/runs/run-view";
import { RunsList } from "@/components/runs/runs-list";
import { API_URL } from "@/lib/api/client";
import * as hooks from "@/lib/api/hooks";
import { qk } from "@/lib/api/hooks";
import * as fx from "@/lib/mocks/fixtures";
import { server } from "@/lib/mocks/server";

const push = vi.fn();
let search = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(search),
  usePathname: () => "/",
}));

function client() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}
function wrap(ui: React.ReactElement) {
  const qc = client();
  return { qc, ...render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>) };
}
function hookWrapper() {
  const qc = client();
  const Wrap = ({ children }: { children: React.ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
  return { qc, Wrap };
}

const CALL_ID = fx.CALL_SUMMARIES[0].id;

describe("B8 hooks", () => {
  it("lists agent versions, newest first in the fixture", async () => {
    const { Wrap } = hookWrapper();
    const { result } = renderHook(() => hooks.useListAgentVersions(fx.AGENT_ID), { wrapper: Wrap });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.items.map((v) => v.label)).toEqual(["v3", "v2"]);
  });

  it("lists gauntlets, filtered by agent", async () => {
    const { Wrap } = hookWrapper();
    const mine = renderHook(() => hooks.useListGauntlets({ agentId: fx.AGENT_ID }), { wrapper: Wrap });
    const other = renderHook(() => hooks.useListGauntlets({ agentId: fx.fixtureId("agt", 7) }), { wrapper: Wrap });
    await waitFor(() => expect(mine.result.current.isSuccess && other.result.current.isSuccess).toBe(true));
    expect(mine.result.current.data?.items.map((g) => g.id)).toEqual([fx.GAUNTLET_ID]);
    expect(other.result.current.data?.items).toEqual([]);
  });

  it("reads workspace stats", async () => {
    const { Wrap } = hookWrapper();
    const { result } = renderHook(() => hooks.useGetWorkspaceStats(), { wrapper: Wrap });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toMatchObject({ runs: 2, fixes_verified: 0 });
  });

  it("regenerates a scenario: queued first, then ready with the new scenario", async () => {
    const { Wrap } = hookWrapper();
    const sid = fx.SCENARIOS[0].id;
    const start = renderHook(() => hooks.useRegenerateScenario(sid), { wrapper: Wrap });
    let job: { job_id: string; status: string } | undefined;
    await act(async () => {
      job = await start.result.current.mutateAsync();
    });
    expect(job?.status).toBe("queued");
    const poll = renderHook(() => hooks.useGetScenarioRegeneration(sid, job!.job_id, 20), { wrapper: Wrap });
    await waitFor(() => expect(poll.result.current.data?.status).toBe("ready"), { timeout: 3000 });
    expect(poll.result.current.data?.scenario?.title).toContain("(regenerated)");
  });

  it("locking a finding also invalidates workspace stats", async () => {
    const { qc, Wrap } = hookWrapper();
    qc.setQueryData(qk.workspaceStats, fx.WORKSPACE_STATS);
    const { result } = renderHook(() => hooks.useLockFinding(), { wrapper: Wrap });
    await act(async () => {
      await result.current.mutateAsync(fx.FINDING_ID);
    });
    expect(qc.getQueryState(qk.workspaceStats)?.isInvalidated).toBe(true);
  });
});

describe("run aggregates", () => {
  const AGG = {
    ...fx.RUN_DONE,
    pass_rate: 0.25,
    contradicted_count: 7,
    fixes_verified_count: 3,
    latency_p50_ms: 2400,
    latency_p95_ms: 5100,
    verdict_counts: { pass: 1, fail: 3, inconclusive: 0 },
  };

  it("run view stat tiles read the API aggregates, not the calls on screen", async () => {
    server.use(http.get(`${API_URL}/runs/:id`, () => HttpResponse.json(AGG)));
    wrap(<RunView id={fx.RUN_ID} />);
    const tile = async (label: string) => (await screen.findByText(label)).closest(".hk-stat") as HTMLElement;
    await waitFor(async () => expect(await tile("Pass rate")).toHaveTextContent("25"), { timeout: 5000 });
    expect(await tile("Pass rate")).toHaveTextContent("1 of 4 judged calls");
    await waitFor(async () => expect(await tile("Contradicted claims")).toHaveTextContent("7"), { timeout: 5000 });
    await waitFor(async () => expect(await tile("Fixes verified")).toHaveTextContent("3"), { timeout: 5000 });
    await waitFor(async () => expect(await tile("Agent latency p50")).toHaveTextContent("2.4"), { timeout: 5000 });
    expect(await tile("Agent latency p50")).toHaveTextContent("5.1 s at p95");
  });

  it("the runs list shows pass rate and contradicted count from the list payload and the fixes verified tile", async () => {
    server.use(
      http.get(`${API_URL}/runs`, () =>
        HttpResponse.json({ items: [{ ...fx.RUN_SUMMARY, status: "done", pass_rate: 0.25, contradicted_count: 7 }], next_cursor: null }),
      ),
      http.get(`${API_URL}/workspace/stats`, () => HttpResponse.json({ runs: 4, calls: 20, contradicted: 9, fixes_verified: 6 })),
    );
    wrap(<RunsList />);
    const row = (await screen.findByRole("link", { name: "Run #128" })).closest("tr")!;
    expect(within(row).getByText("25%")).toBeInTheDocument();
    expect(within(row).getByText("7")).toBeInTheDocument();
    const tile = (await screen.findByText("Fixes verified (7 days)")).closest(".hk-stat") as HTMLElement;
    await waitFor(() => expect(tile).toHaveTextContent("6"));
  });
});

describe("call detail metrics and audio", () => {
  it("Timeline shows p95 and agent vs heckler latency", async () => {
    wrap(<CallDetail callId={CALL_ID} />);
    await screen.findAllByTestId("receipt");
    fireEvent.click(screen.getByRole("tab", { name: "Timeline" }));
    expect(screen.getByText("Latency p95").parentElement).toHaveTextContent("3.0 s");
    expect(screen.getByText("Agent latency p50 · p95").parentElement).toHaveTextContent("1.8 s · 3.0 s");
    expect(screen.getByText("Heckler latency p50 · p95").parentElement).toHaveTextContent("1.0 s · 1.2 s");
  });

  it("falls back gracefully when the call has no audio", async () => {
    wrap(<CallDetail callId={CALL_ID} />);
    await screen.findAllByTestId("receipt");
    fireEvent.click(screen.getByRole("tab", { name: "Audio" }));
    expect(screen.getByText(/Simulated call: no recording/)).toBeInTheDocument();
  });

  it("uses call.audio when present", async () => {
    const created: string[] = [];
    vi.stubGlobal(
      "Audio",
      class {
        currentTime = 0;
        preload = "";
        constructor(url: string) {
          created.push(url);
        }
        pause() {}
        play() {
          return Promise.resolve();
        }
      },
    );
    server.use(
      http.get(`${API_URL}/calls/:id`, () =>
        HttpResponse.json({ ...fx.CALLS[CALL_ID], audio: { url: "https://audio.test/call-1.mp3", expires_at: "2026-12-05T00:00:00Z", channels: ["agent", "heckler"] } }),
      ),
    );
    wrap(<CallDetail callId={CALL_ID} />);
    await screen.findAllByTestId("receipt");
    fireEvent.click(screen.getByRole("tab", { name: "Audio" }));
    expect(created).toEqual(["https://audio.test/call-1.mp3"]);
    expect(screen.queryByText(/Simulated call: no recording/)).toBeNull();
    vi.unstubAllGlobals();
  });
});

describe("new run repeat", () => {
  it("offers 1 to 5 and the estimate follows", async () => {
    search = `gauntlet=${fx.GAUNTLET_ID}`;
    wrap(<NewRun />);
    const select = await screen.findByLabelText("Repeat count");
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["1", "2", "3", "4", "5"]);
    const calls = () => screen.getByText("Calls").nextElementSibling;
    await waitFor(() => expect(calls()).toHaveTextContent("5"), { timeout: 3000 });
    fireEvent.change(select, { target: { value: "3" } });
    await waitFor(() => expect(calls()).toHaveTextContent("15"), { timeout: 3000 });
    expect(screen.getByText("Estimated cost").nextElementSibling).toHaveTextContent("$15.00");
  });
});

describe("agents and gauntlets", () => {
  it("the agents list shows last_run", async () => {
    wrap(<AgentsList />);
    expect(await screen.findByText("67% pass")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /67% pass/ })).toHaveAttribute("href", `/runs/${fx.RUN_ID}`);
  });

  it("the gauntlets page lists gauntlets from listGauntlets", async () => {
    wrap(<GauntletsList />);
    const link = await screen.findByRole("link", { name: "Booking basics" });
    expect(link).toHaveAttribute("href", `/gauntlets/${fx.GAUNTLET_ID}`);
    expect(screen.getByText("5 scenarios")).toBeInTheDocument();
  });

  it("agent detail lists gauntlets and every version from the API", async () => {
    wrap(<AgentDetail id={fx.AGENT_ID} />);
    const versions = await screen.findByRole("list", { name: "Versions" });
    await waitFor(() => expect(within(versions).getAllByRole("listitem")).toHaveLength(2));
    expect(within(versions).getByText("v2")).toBeInTheDocument();
    const gauntlets = await screen.findByRole("list", { name: "Gauntlets" });
    expect(within(gauntlets).getByRole("link", { name: "Booking basics" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Start a run" })).toHaveAttribute("href", `/runs/new?gauntlet=${fx.GAUNTLET_ID}`);
  });

  it("Regenerate on a scenario card shows a loader while the job is held, then the new scenario", async () => {
    // Hold the job poll on a gate we control, so the loader's lifetime doesn't depend on timers or machine speed.
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const regenerated = { ...fx.SCENARIOS[0], title: `${fx.SCENARIOS[0].title} (regenerated)` };
    server.use(
      http.get(`${API_URL}/scenarios/:id/regenerate/:job_id`, async ({ params }) => {
        await gate;
        return HttpResponse.json({ job_id: params.job_id, status: "ready", scenario: regenerated });
      }),
    );
    wrap(<GauntletEditor id={fx.GAUNTLET_ID} />);
    await screen.findAllByTestId("scenario-card");
    fireEvent.click(screen.getByRole("button", { name: "Regenerate scenario 1" }));
    // The request is held, so the loader must still be there: no race with the response.
    expect(await screen.findByText("Writing a fresh version of this scenario…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Regenerate scenario 1" })).toBeDisabled();
    release();
    expect(await screen.findByText(regenerated.title)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Writing a fresh version of this scenario…")).toBeNull());
    // The regenerated scenario is saved server-side, so the editor is not dirty.
    expect(screen.getByTestId("dirty-status")).toHaveTextContent("No changes");
  });

  it("shows an error when regeneration fails", async () => {
    server.use(http.post(`${API_URL}/scenarios/:id/regenerate`, () => HttpResponse.json(fx.errorBody("internal_error", "Generation is unavailable"), { status: 500 })));
    wrap(<GauntletEditor id={fx.GAUNTLET_ID} />);
    await screen.findAllByTestId("scenario-card");
    fireEvent.click(screen.getByRole("button", { name: "Regenerate scenario 1" }));
    expect(await screen.findByText("Generation is unavailable")).toBeInTheDocument();
  });
});
