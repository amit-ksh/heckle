import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, renderHook, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { UsageMeter } from "@/components/billing/usage-meter";
import { RefusalPrompt } from "@/components/billing/upgrade-prompt";
import { ApiError } from "@/lib/api/client";
import { useGetWorkspace, useGetWorkspaceUsage } from "@/lib/api/hooks";
import { billingRefusal } from "@/lib/billing/refusal";
import { normalisePlan, planAllows } from "@/lib/billing/plans";
import { setMockPlan } from "@/lib/mocks/plan";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/runs", useSearchParams: () => new URLSearchParams() }));

function wrapper() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  function Wrapper({ children }: { children: React.ReactNode }) {
    return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
  }
  return Wrapper;
}

describe("plans", () => {
  it("normalises the workspace plan and gates features", () => {
    expect(normalisePlan("Pro")).toBe("pro");
    expect(normalisePlan("enterprise")).toBe("free");
    expect(normalisePlan(undefined)).toBe("free");
    expect(planAllows("free", "custom_hecklers")).toBe(false);
    expect(planAllows("pro", "security_pack")).toBe(true);
    expect(planAllows("pro", "ci_gate")).toBe(false);
    expect(planAllows("team", "alerts")).toBe(true);
  });
});

describe("billing refusals", () => {
  it("explains insufficient_credits with the needed and remaining counts", () => {
    const r = billingRefusal(new ApiError(429, "insufficient_credits", "No", { needed: 20, remaining: 18, upgrade_url: "/pricing" }));
    expect(r).toMatchObject({ code: "insufficient_credits", needed: 20, remaining: 18, href: "/pricing" });
    expect(r?.body).toContain("20 credits");
    expect(r?.body).toContain("18 left");
  });

  it("names the feature and plan for feature_required", () => {
    const r = billingRefusal(new ApiError(403, "feature_required", "No", { feature: "security_pack", required_plan: "pro", upgrade_url: "/pricing" }));
    expect(r?.title).toBe("The security pack needs Pro");
    expect(r?.cta).toBe("Upgrade to Pro");
  });

  it("explains real_agent_limit and ignores other errors and unsafe links", () => {
    expect(billingRefusal(new ApiError(403, "real_agent_limit", "No", { limit: 1, upgrade_url: "//evil.test" }))).toMatchObject({ code: "real_agent_limit", href: "/pricing" });
    expect(billingRefusal(new ApiError(403, "forbidden", "No"))).toBeNull();
    expect(billingRefusal(new Error("x"))).toBeNull();
  });

  it("renders the prompt with a link", () => {
    render(<RefusalPrompt error={new ApiError(403, "feature_required", "No", { feature: "custom_hecklers", required_plan: "pro" })} />);
    expect(screen.getByRole("link", { name: "Upgrade to Pro" })).toHaveAttribute("href", "/pricing");
  });
});

describe("usage", () => {
  it("reads the workspace plan and usage from the API", async () => {
    setMockPlan("free");
    const { result } = renderHook(() => ({ ws: useGetWorkspace(), usage: useGetWorkspaceUsage() }), { wrapper: wrapper() });
    await waitFor(() => expect(result.current.usage.data).toBeDefined());
    expect(result.current.ws.data?.plan).toBe("free");
    expect(result.current.usage.data).toMatchObject({ plan: "free", credits_granted: 30, credits_remaining: 18 });
  });

  it("renders the usage meter", async () => {
    const Wrap = wrapper();
    render(
      <Wrap>
        <UsageMeter />
      </Wrap>,
    );
    expect(await screen.findByTestId("credits-remaining")).toHaveTextContent("216 of 300 min left");
    expect(screen.getByRole("progressbar", { name: "Call credits used this month" })).toHaveAttribute("aria-valuenow", "84");
  });
});
