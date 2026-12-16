import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthScreen } from "@/components/auth/auth-screen";
import { EmptyState } from "@/components/shell/empty-state";
import { activeId } from "@/components/shell/nav";
import { MOCK_BAD_PASSWORD } from "@/lib/auth/actions";
import { isAppPath, safeRedirect } from "@/lib/auth/config";
import { describeAuthError } from "@/lib/auth/errors";

const push = vi.fn();
let search = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: push }),
  useSearchParams: () => new URLSearchParams(search),
  usePathname: () => "/runs",
}));

beforeEach(() => {
  push.mockClear();
  search = "";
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
  it("maps Amplify auth error codes to plain language", () => {
    expect(describeAuthError({ code: "INVALID_EMAIL_OR_PASSWORD", status: 401 })).toMatch(/email and password don't match/);
    expect(describeAuthError({ code: "USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL" })).toMatch(/already uses that email/);
    expect(describeAuthError({ code: "PASSWORD_TOO_SHORT" })).toMatch(/at least 10/);
    expect(describeAuthError({ code: "x", status: 0 })).toMatch(/Can't reach Heckle/);
    expect(describeAuthError({ status: 429, retryAfter: 30 })).toMatch(/in 30 seconds/);
    expect(describeAuthError(null)).toMatch(/Something went wrong/);
  });
  it("derives the active nav id from the route", () => {
    expect(activeId("/runs/run_1")).toBe("runs");
    expect(activeId("/settings")).toBe("settings");
    expect(activeId("/unknown")).toBe("");
  });
});

describe("AuthScreen (dev bypass)", () => {
  const fill = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  it("asks for email and password, with no Google or code step", () => {
    render(<AuthScreen mode="sign-in" />);
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
    expect(screen.queryByRole("button", { name: /google/i })).toBeNull();
    expect(screen.queryByLabelText(/code/i)).toBeNull();
    expect(screen.getByRole("link", { name: "Forgot your password?" })).toHaveAttribute("href", "/forgot-password");
  });

  it("validates before calling the backend", async () => {
    render(<AuthScreen mode="sign-in" />);
    fill("Email", "nope");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });

  it("shows a friendly error for a wrong password, then signs in", async () => {
    render(<AuthScreen mode="sign-in" />);
    fill("Email", "ada@example.com");
    fill("Password", MOCK_BAD_PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/email and password don't match/);

    fill("Password", "correct-horse-battery");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/runs"));
  });

  it("sign-up asks for a name and a password of at least 10 characters", async () => {
    render(<AuthScreen mode="sign-up" />);
    fill("Name", "Ada");
    fill("Email", "ada@example.com");
    fill("Password", "short");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Use at least 10 characters.")).toBeInTheDocument();

    fill(/^Password/, "long-enough-password");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/runs"));
  });

  it("forgot password confirms without revealing whether the account exists", async () => {
    render(<AuthScreen mode="forgot" />);
    fill("Email", "ada@example.com");
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByText(/If an account uses ada@example.com/)).toBeInTheDocument();
  });

  it("reset checks the passwords match", async () => {
    search = "token=tok_1";
    render(<AuthScreen mode="reset" />);
    fill("New password", "long-enough-password");
    fill("Confirm new password", "something-else-entirely");
    fireEvent.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByText("The passwords don't match.")).toBeInTheDocument();

    fill(/^Confirm new password/, "long-enough-password");
    fireEvent.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByText(/password is changed/)).toBeInTheDocument();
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
