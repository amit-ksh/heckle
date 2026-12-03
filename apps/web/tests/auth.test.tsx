import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthScreen } from "@/components/auth/auth-screen";
import { EmptyState } from "@/components/shell/empty-state";
import { activeId } from "@/components/shell/nav";
import { MOCK_CODE, isAppPath, safeRedirect } from "@/lib/auth/config";
import { describeError } from "@/lib/auth/use-auth-flow";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: push }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/runs",
}));

beforeEach(() => {
  push.mockClear();
  document.cookie = "heckle-mock-auth=signed-out; path=/";
});

describe("auth config", () => {
  it("only follows same-site relative redirects", () => {
    expect(safeRedirect("/agents")).toBe("/agents");
    expect(safeRedirect("//evil.test")).toBe("/runs");
    expect(safeRedirect("https://evil.test")).toBe("/runs");
    expect(safeRedirect(null)).toBe("/runs");
  });
  it("protects app routes and leaves public ones alone", () => {
    for (const p of ["/agents", "/runs/run_1", "/settings", "/locked"]) expect(isAppPath(p)).toBe(true);
    for (const p of ["/", "/get-heckled", "/r/abc", "/sign-in", "/runs-extra"]) expect(isAppPath(p)).toBe(false);
  });
  it("maps clerk error codes to plain language", () => {
    expect(describeError({ code: "form_code_incorrect" })).toMatch(/isn't right/);
    expect(describeError({ code: "x", longMessage: "Custom" })).toBe("Custom");
    expect(describeError(null)).toMatch(/Something went wrong/);
  });
  it("derives the active nav id from the route", () => {
    expect(activeId("/runs/run_1")).toBe("runs");
    expect(activeId("/settings")).toBe("settings");
    expect(activeId("/unknown")).toBe("");
  });
});

describe("AuthScreen (dev bypass)", () => {
  it("offers Google and email code only, no password", () => {
    render(<AuthScreen mode="sign-in" />);
    expect(screen.getByRole("button", { name: "Continue with Google" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.queryByLabelText(/password/i)).toBeNull();
  });

  it("validates the email before sending a code", async () => {
    render(<AuthScreen mode="sign-in" />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.queryByLabelText("6-digit code")).toBeNull();
  });

  it("rejects a wrong code, resends, then accepts the right one", async () => {
    render(<AuthScreen mode="sign-in" />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ada@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    const code = await screen.findByLabelText(/^6-digit code/);

    fireEvent.change(code, { target: { value: "000000" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(/That code isn't right/)).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Resend code" }));
    });
    await waitFor(() => expect(screen.getByText("Code sent again to ada@example.com.")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText(/^6-digit code/), { target: { value: MOCK_CODE } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/runs"));
  });

  it("shows the continue panel when already signed in", () => {
    document.cookie = "heckle-mock-auth=; path=/; max-age=0";
    render(<AuthScreen mode="sign-in" />);
    expect(screen.getByText(/already signed in/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Continue to Heckle" })).toHaveAttribute("href", "/runs");
  });
});

describe("EmptyState", () => {
  it("renders the title, body and action", () => {
    render(<EmptyState icon="list" title="No runs yet" body="Run a gauntlet." action={{ label: "Go", href: "/agents" }} />);
    expect(screen.getByRole("heading", { name: "No runs yet" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go" })).toHaveAttribute("href", "/agents");
  });
});
