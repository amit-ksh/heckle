import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { InviteView, inviteProblem } from "@/components/invite/invite-view";
import { SettingsView } from "@/components/shell/settings";
import { WorkspaceSwitcher } from "@/components/shell/workspace-switcher";
import { API_URL, ApiError, setTokenGetter } from "@/lib/api/client";
import * as hooks from "@/lib/api/hooks";
import { hasSessionCookie, sessionCookieNames } from "@/lib/auth/session-cookie";
import { useWorkspaces } from "@/lib/auth/use-workspaces";
import { WORKSPACE_KEY, getSelectedWorkspace, resolveWorkspace, setSelectedWorkspace } from "@/lib/auth/workspace-selection";
import * as fx from "@/lib/mocks/fixtures";
import { setMockPlan } from "@/lib/mocks/plan";
import { server } from "@/lib/mocks/server";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: push, back: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/settings",
}));

function makeClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}
function wrap(ui: React.ReactElement, qc = makeClient()) {
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

beforeEach(() => {
  push.mockClear();
  localStorage.clear();
  setSelectedWorkspace(null);
  document.cookie = "heckle-mock-auth=; path=/; max-age=0";
});

describe("workspace selection", () => {
  it("defaults to the personal workspace and keeps a valid selection", () => {
    const options = [
      { id: "a", personal: true },
      { id: "b", personal: false },
    ];
    expect(resolveWorkspace(options, null)).toEqual({ current: options[0], stale: false });
    expect(resolveWorkspace(options, "b")).toEqual({ current: options[1], stale: false });
  });

  it("falls back to personal and flags a selection the API no longer lists", () => {
    const options = [
      { id: "a", personal: true },
      { id: "b", personal: false },
    ];
    expect(resolveWorkspace(options, "gone")).toEqual({ current: options[0], stale: true });
  });

  it("persists in localStorage under heckle.workspace", () => {
    setSelectedWorkspace("wsp_x");
    expect(localStorage.getItem(WORKSPACE_KEY)).toBe("wsp_x");
    expect(WORKSPACE_KEY).toBe("heckle.workspace");
    expect(getSelectedWorkspace()).toBe("wsp_x");
    setSelectedWorkspace(null);
    expect(localStorage.getItem("heckle.workspace")).toBeNull();
  });

  it("clears a stale selection once the list loads", async () => {
    setSelectedWorkspace("wsp_deleted");
    const { result } = renderHook(() => useWorkspaces(), { wrapper: ({ children }) => <QueryClientProvider client={makeClient()}>{children}</QueryClientProvider> });
    await waitFor(() => expect(result.current.isLoaded).toBe(true));
    await waitFor(() => expect(getSelectedWorkspace()).toBeNull());
    expect(result.current.current?.personal).toBe(true);
    expect(result.current.options[0].personal).toBe(true);
  });
});

describe("workspace header", () => {
  async function headerSeen() {
    let seen: string | null | undefined;
    server.use(
      http.get(`${API_URL}/agents`, ({ request }) => {
        seen = request.headers.get("x-heckle-workspace");
        return HttpResponse.json({ items: [], next_cursor: null });
      }),
    );
    setTokenGetter(async () => "tok_1");
    const { result } = renderHook(() => hooks.useListAgents(), { wrapper: ({ children }) => <QueryClientProvider client={makeClient()}>{children}</QueryClientProvider> });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    setTokenGetter(async () => null);
    return seen;
  }

  it("sends X-Heckle-Workspace when a workspace is selected", async () => {
    setSelectedWorkspace(fx.SHARED_WORKSPACE_ID);
    expect(await headerSeen()).toBe(fx.SHARED_WORKSPACE_ID);
  });

  it("sends no header for the personal workspace", async () => {
    expect(await headerSeen()).toBeNull();
  });
});

describe("workspace switcher", () => {
  it("lists workspaces with roles, switches, and creates one", async () => {
    wrap(<WorkspaceSwitcher />);
    const button = await screen.findByRole("button", { name: /^Workspace: Personal workspace/ });
    fireEvent.click(button);
    expect(await screen.findByRole("menuitemradio", { name: /Personal workspace/ })).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByRole("menuitemradio", { name: /Acme Voice/ }));
    await waitFor(() => expect(getSelectedWorkspace()).toBe(fx.SHARED_WORKSPACE_ID));

    fireEvent.click(await screen.findByRole("button", { name: /^Workspace: Acme Voice/ }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Create workspace" }));
    const dialog = await screen.findByRole("dialog", { name: "Create workspace" });
    fireEvent.change(within(dialog).getByLabelText("Workspace name"), { target: { value: "Night shift" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Create workspace" }));
    expect(await screen.findByRole("button", { name: /^Workspace: Night shift/ })).toBeInTheDocument();
    expect(getSelectedWorkspace()).not.toBe(fx.SHARED_WORKSPACE_ID);
  });
});

describe("invite page", () => {
  const renderInvite = (token: string) => wrap(<InviteView token={token} />);

  it("maps API error codes to invite problems", () => {
    expect(inviteProblem(new ApiError(404, "invite_revoked", "x"))).toBe("revoked");
    expect(inviteProblem(new ApiError(410, "invite_used", "x"))).toBe("used");
    expect(inviteProblem(new ApiError(410, "invite_expired", "x"))).toBe("expired");
    expect(inviteProblem(new ApiError(403, "forbidden", "x"))).toBe("mismatch");
    expect(inviteProblem(new ApiError(404, "not_found", "x"))).toBe("invalid");
    expect(inviteProblem(new Error("offline"))).toBe("failed");
  });

  it("asks a signed-out visitor to sign in or sign up and come back", async () => {
    document.cookie = "heckle-mock-auth=signed-out; path=/";
    renderInvite("tok_valid");
    expect(await screen.findByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/sign-in?redirect_url=%2Finvite%2Ftok_valid");
    expect(screen.getByRole("link", { name: "Create an account" })).toHaveAttribute("href", "/sign-up?redirect_url=%2Finvite%2Ftok_valid");
  });

  it("previews the invite, accepts it, switches workspace and goes to runs", async () => {
    renderInvite("tok_valid");
    expect(await screen.findByTestId("invite-workspace")).toHaveTextContent("Acme Voice");
    expect(screen.getByText(/Dev User/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Accept invite" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/runs"));
    expect(getSelectedWorkspace()).toBe(fx.SHARED_WORKSPACE_ID);
  });

  it.each([
    ["tok_mismatch", "mismatch", /different email/],
    ["tok_revoked", "revoked", /was revoked/],
    ["tok_used", "used", /already used/],
    ["tok_expired", "expired", /has expired/],
    ["tok_unknown", "invalid", /can't find this invite/],
  ])("shows a clear state for %s", async (token, state, text) => {
    renderInvite(token);
    const box = await screen.findByTestId(`invite-${state}`);
    expect(box).toHaveTextContent(text);
    expect(screen.queryByRole("button", { name: "Accept invite" })).toBeNull();
  });

  it("shows the problem when accepting is refused", async () => {
    server.use(http.post(`${API_URL}/invites/:token/accept`, () => HttpResponse.json(fx.errorBody("forbidden", "wrong email"), { status: 403 })));
    renderInvite("tok_valid");
    fireEvent.click(await screen.findByRole("button", { name: "Accept invite" }));
    expect(await screen.findByTestId("invite-mismatch")).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });
});

describe("members and invites in settings", () => {
  async function openAcmeAsTeam() {
    setMockPlan("team");
    setSelectedWorkspace(fx.SHARED_WORKSPACE_ID);
    wrap(<SettingsView />);
    return screen.findByRole("table", { name: "Members" });
  }

  it("lists the team with role selects and changes a role", async () => {
    const table = await openAcmeAsTeam();
    const select = await within(table).findByLabelText("Role for Tess Tester");
    fireEvent.change(select, { target: { value: "viewer" } });
    await waitFor(() => expect(within(table).getByLabelText("Role for Tess Tester")).toHaveValue("viewer"));
  });

  it("surfaces the last-admin conflict", async () => {
    const table = await openAcmeAsTeam();
    fireEvent.change(await within(table).findByLabelText("Role for Dev User"), { target: { value: "tester" } });
    expect(await screen.findByTestId("members-error")).toHaveTextContent(/at least one admin/);
  });

  it("removes a member after confirming", async () => {
    const table = await openAcmeAsTeam();
    fireEvent.click(await within(table).findByRole("button", { name: "Remove Vic Viewer" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
    await waitFor(() => expect(within(table).queryByText("Vic Viewer")).toBeNull());
  });

  it("invites by email and shows a copyable link, then revokes it", async () => {
    await openAcmeAsTeam();
    fireEvent.click(await screen.findByRole("button", { name: "Invite people" }));
    const drawer = await screen.findByRole("dialog", { name: "Invite people" });
    fireEvent.change(within(drawer).getByLabelText("Email address"), { target: { value: "new@heckle.local" } });
    fireEvent.click(within(drawer).getByRole("button", { name: "Create invite link" }));
    const link = await within(drawer).findByLabelText("Invite link");
    expect((link as HTMLInputElement).value).toMatch(/\/invite\/inv_/);
    const list = await within(drawer).findByRole("list", { name: "Pending invites" });
    fireEvent.click(within(list).getByRole("button", { name: "Revoke invite for new@heckle.local" }));
    await waitFor(() => expect(within(drawer).getByText("No pending invites.")).toBeInTheDocument());
  });

  it("hides invite management in a personal workspace", async () => {
    wrap(<SettingsView />);
    await screen.findByRole("table", { name: "Members" });
    expect(screen.queryByRole("button", { name: "Invite people" })).toBeNull();
    expect(screen.getByText(/personal workspace/i, { selector: ".set__note" })).toBeInTheDocument();
  });

  it("explains that invites and roles need the Team plan", async () => {
    setSelectedWorkspace(fx.SHARED_WORKSPACE_ID);
    wrap(<SettingsView />);
    expect(await screen.findByText(/Invites and role changes are on the Team plan/)).toBeInTheDocument();
  });
});

describe("session cookie guard", () => {
  const jar = (...names: string[]) => ({ has: (n: string) => names.includes(n) });
  const url = "https://abc123.backend.amplify.app";

  it("finds the host-locked cookie the browser client writes, chunked or not", () => {
    expect(hasSessionCookie(jar("__Host-backend-abc123-auth-token.session"), url)).toBe(true);
    expect(hasSessionCookie(jar("__Host-backend-abc123-auth-token.session.0"), url)).toBe(true);
    expect(hasSessionCookie(jar("backend-abc123-auth-token.session"), url)).toBe(true);
  });

  it("is false without one, or for another backend's cookie", () => {
    expect(hasSessionCookie(jar(), url)).toBe(false);
    expect(hasSessionCookie(jar("__Host-backend-other-auth-token.session"), url)).toBe(false);
    expect(sessionCookieNames("not a url")).toContain("__Host-backend-auth-token.session");
  });
});
