import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { FindingsList } from "@/components/calls/findings-list";
import { LockedList } from "@/components/calls/locked-list";
import { delta } from "@/components/locked/version-compare";
import { VersionCompare } from "@/components/locked/version-compare";
import { GetHeckledFlow, retryAfterText } from "@/components/public/get-heckled-flow";
import { PublicReport } from "@/components/public/public-report";
import { API_URL } from "@/lib/api/client";
import * as fx from "@/lib/mocks/fixtures";
import { server } from "@/lib/mocks/server";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), useSearchParams: () => new URLSearchParams() }));

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { qc, ...render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>) };
}

/** Locks the fixture finding through the (mock) API, so listLockedTests returns it. */
async function lockFixture() {
  const res = await fetch(`${API_URL}/findings/${fx.FINDING_ID}/lock`, { method: "POST" });
  expect(res.status).toBe(201);
}

async function startVerify(version: RegExp) {
  fireEvent.click(await screen.findByRole("button", { name: "Verify on version…" }));
  const select = await screen.findByLabelText("Agent version");
  await waitFor(() => expect(within(select).getAllByRole("option").length).toBeGreaterThan(1));
  fireEvent.change(select, { target: { value: within(select).getByRole("option", { name: version }).getAttribute("value") } });
  fireEvent.click(screen.getByRole("button", { name: "Verify" }));
}

describe("locked findings", () => {
  it("filters locked findings and links to the locked test", async () => {
    await lockFixture();
    wrap(<FindingsList />);
    fireEvent.click(await screen.findByRole("tab", { name: /Locked/ }));
    const link = await screen.findByRole("link", { name: "View locked test" });
    expect(link).toHaveAttribute("href", `/locked#test-${fx.LOCK_ID}`);
    expect(screen.getAllByText("Locked").length).toBeGreaterThan(1);
  });
});

describe("locked tests and verification", () => {
  it("lists the locked test with its claim, failed-on version and no verdict yet", async () => {
    await lockFixture();
    wrap(<LockedList />);
    const row = await screen.findByTestId("locked-test");
    expect(within(row).getByText(fx.SCENARIOS[0].title)).toBeInTheDocument();
    expect(within(row).getByText(/Perfect, you're booked for Tuesday at 3 PM/)).toBeInTheDocument();
    expect(await within(row).findByText("Agent v2")).toBeInTheDocument();
    expect(within(row).getByText("Not verified yet")).toBeInTheDocument();
  });

  it("shows Fix verified with a before and after side by side", async () => {
    await lockFixture();
    wrap(<LockedList />);
    await startVerify(/v3/);
    expect(await screen.findByTestId("verify-pending")).toBeInTheDocument();
    const result = await screen.findByTestId("verify-result", {}, { timeout: 6000 });
    expect(result).toHaveAttribute("data-outcome", "fix_verified");
    const compare = within(result).getByTestId("fix-compare");
    expect(within(compare).getByText(/Before · v2/)).toBeInTheDocument();
    expect(within(compare).getByText(/After · v3/)).toBeInTheDocument();
    expect(within(compare).getByText(/Perfect, you're booked for Tuesday at 3 PM/)).toBeInTheDocument();
    expect(within(compare).getByText(/Got it, Tuesday at 4 PM instead/)).toBeInTheDocument();
    // The latest result lands on the row.
    expect((await screen.findAllByText("Fix verified")).length).toBeGreaterThan(1);
  }, 10_000);

  it("shows Still failing when the old answer comes back", async () => {
    await lockFixture();
    wrap(<LockedList />);
    await startVerify(/v2/);
    const result = await screen.findByTestId("verify-result", {}, { timeout: 6000 });
    expect(result).toHaveAttribute("data-outcome", "still_failing");
    expect(within(result).getAllByText("Still failing").length).toBeGreaterThan(0);
  }, 10_000);

  it("never shows a call that couldn't connect as a failure", async () => {
    await lockFixture();
    const { container } = wrap(<LockedList />);
    // A version created in the app: the mock agent never picks up.
    server.use(
      http.get(`${API_URL}/agents/:id/versions`, () =>
        HttpResponse.json({ items: [{ ...fx.VERSION, id: fx.fixtureId("av", 14), label: "v4", created_at: "2026-12-04T00:00:00Z" }, fx.VERSION, fx.PREV_VERSION], next_cursor: null }),
      ),
    );
    await startVerify(/v4/);
    const result = await screen.findByTestId("verify-result", {}, { timeout: 6000 });
    expect(result).toHaveAttribute("data-outcome", "couldnt_connect");
    expect(within(result).getByText("Couldn't connect")).toBeInTheDocument();
    expect(within(result).getByText(/not a failure of v4/)).toBeInTheDocument();
    expect(within(result).queryByText("Still failing")).toBeNull();
    expect(within(result).queryByText("Fix verified")).toBeNull();
    expect(container.querySelector("[data-testid=fix-compare]")).toBeNull();
    // The row keeps saying it was never verified.
    expect(screen.getByText("Not verified yet")).toBeInTheDocument();
  }, 10_000);
});

describe("locked tests from the API", () => {
  it("lists tests from listLockedTests, with no session-only caveat", async () => {
    await lockFixture();
    wrap(<LockedList />);
    expect(await screen.findByTestId("locked-test")).toBeInTheDocument();
    expect(screen.queryByText(/this session/i)).toBeNull();
    expect(screen.queryByText(/can't be listed/i)).toBeNull();
  });

  it("shows an empty state when nothing is locked", async () => {
    wrap(<LockedList />);
    expect(await screen.findByText("No locked tests yet")).toBeInTheDocument();
  });

  it("reads the latest verification verdict and the failed-on version from the API", async () => {
    server.use(
      http.get(`${API_URL}/locked-tests`, () => HttpResponse.json({ items: [{ ...fx.LOCKED_TEST, latest_verification: fx.VERIFICATION }], next_cursor: null })),
    );
    wrap(<LockedList />);
    const row = await screen.findByTestId("locked-test");
    expect(within(row).getByText("Fix verified")).toBeInTheDocument();
    expect(within(row).queryByText("Not verified yet")).toBeNull();
    // The failure was first seen on the verification's "before" version: v2, consistent with its receipt.
    expect(within(row).getByText("Agent v2")).toBeInTheDocument();
  });

  it("offers the versions from listAgentVersions in the picker", async () => {
    await lockFixture();
    wrap(<LockedList />);
    fireEvent.click(await screen.findByRole("button", { name: "Verify on version…" }));
    const select = await screen.findByLabelText("Agent version");
    await waitFor(() => expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["Clinic booking line · v3", "Clinic booking line · v2"]));
  });
});

describe("version comparison", () => {
  it("derives per-scenario deltas from each version's latest run", () => {
    const cell = (o: "pass" | "fail" | "no-answer" | null) => ({ outcome: o, label: "" });
    expect(delta(cell("fail"), cell("pass"))).toBe("Fixed");
    expect(delta(cell("pass"), cell("fail"))).toBe("Regressed");
    expect(delta(cell("pass"), cell("pass"))).toBe("No change");
    expect(delta(cell("no-answer"), cell("pass"))).toBe("Not comparable");
  });

  it("compares v2 to v3 on the agent page", async () => {
    wrap(<VersionCompare agent={fx.AGENT} />);
    const table = await screen.findByRole("table", {}, { timeout: 5000 });
    const row = (title: string) => within(table).getByText(title).closest("tr")!;
    expect(within(row(fx.SCENARIOS[2].title)).getByText("Fixed")).toBeInTheDocument();
    expect(within(row(fx.SCENARIOS[0].title)).getByText("No change")).toBeInTheDocument();
    expect(within(row(fx.SCENARIOS[4].title)).getByText("Not comparable")).toBeInTheDocument();
  });
});

describe("public report card", () => {
  it("renders signed out with the receipt and a CTA", async () => {
    wrap(<PublicReport token={fx.SHARE_TOKEN} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Clinic booking line" })).toBeInTheDocument();
    expect(screen.getByText("Pass rate")).toBeInTheDocument();
    expect(screen.getByText("67")).toBeInTheDocument();
    expect(within(screen.getByTestId("public-receipt")).getAllByText(/Perfect, you.re booked for Tuesday at 3 PM/).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: /Heckle your own agent/ })).toHaveAttribute("href", "/get-heckled");
  });

  it("shows the gauntlet name, the hecklers used and who spoke", async () => {
    wrap(<PublicReport token={fx.SHARE_TOKEN} />);
    expect(await screen.findByText("Gauntlet: Booking basics")).toBeInTheDocument();
    expect(screen.getByTestId("hecklers-used")).toHaveTextContent("The Mind-Changer, The Straight Shooter");
    const receipt = screen.getByTestId("public-receipt");
    expect(within(receipt).getAllByText("Caller").length).toBeGreaterThan(0);
    expect(within(receipt).queryByText("Call")).toBeNull();
  });

  it("gives an unknown token the friendly not-found state", async () => {
    wrap(<PublicReport token="nope" />);
    expect(await screen.findByTestId("report-not-found")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "This report card isn't available." })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Heckle your own agent/ })).toBeInTheDocument();
  });
});

describe("get heckled", () => {
  function fill(number: string, about = "Books dental visits.", attest = true) {
    fireEvent.change(screen.getByLabelText("Your agent's number"), { target: { value: number } });
    fireEvent.change(screen.getByLabelText(/^What does the agent do/), { target: { value: about } });
    if (attest) fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Heckle my agent" }));
  }

  it("validates the number, the description and the attestation", async () => {
    wrap(<GetHeckledFlow />);
    fill("415 555", "", false);
    expect(await screen.findByText(/Enter the number with its country code/)).toBeInTheDocument();
    expect(screen.getByText("Say in one line what your agent does.")).toBeInTheDocument();
    expect(screen.getByText(/Confirm you own this number/)).toBeInTheDocument();
  });

  it("walks through Dialling, Heckling and Judging to the teaser", async () => {
    wrap(<GetHeckledFlow pollMs={20} />);
    fill("+1 415 555 0142");
    const live = await screen.findByTestId("heckle-live");
    expect(live).toBeInTheDocument();
    expect(await screen.findByTestId("heckle-teaser")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "Sign up to see the full report" });
    expect(links[0]).toHaveAttribute("href", `/sign-up?claim=${fx.SIGNUP_TOKEN}&heckle=${fx.fixtureId("pub", 900)}`);
    // The real teaser receipt from the API, with speaker labels.
    expect(screen.getAllByText(/Caller|Agent/).length).toBeGreaterThan(0);
  });

  it("shows a friendly not-connected state when the heckle fails", async () => {
    wrap(<GetHeckledFlow pollMs={20} />);
    fill("+1 415 555 0199");
    const state = await screen.findByTestId("heckle-unreachable");
    expect(within(state).getByText(/couldn't reach that number/)).toBeInTheDocument();
    expect(within(state).queryByText(/fail/i)).toBeNull();
  });

  it("shows the retry-after when rate limited", async () => {
    wrap(<GetHeckledFlow />);
    fill("+1 415 555 0429");
    const alert = await screen.findByText(/Try again in 1 minute 30 seconds/);
    expect(alert.closest("[data-error-code]")).toHaveAttribute("data-error-code", "rate_limited");
    expect(retryAfterText(45)).toBe("45 seconds");
  });

  it("explains a number that isn't authorised and one that is blocked", async () => {
    wrap(<GetHeckledFlow />);
    fill("+1 415 555 0403");
    expect(await screen.findByText(/can't confirm you may test this number/)).toBeInTheDocument();
    fill("+1 911 555 0100", "Books visits.", false);
    expect(await screen.findByText(/Emergency numbers, premium-rate numbers and short codes are blocked/)).toBeInTheDocument();
  });
});
