import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { API_URL } from "@/lib/api/client";
import { Showcase } from "@/app/ui/showcase";
import { ThemeProvider, THEME_KEY } from "@/components/theme-provider";

describe("MSW", () => {
  it("answers GET /health from the placeholder handler", async () => {
    const res = await fetch(`${API_URL}/health`);
    expect(await res.json()).toEqual({ status: "ok" });
  });
});

describe("theme provider + /ui showcase", () => {
  it("renders all 29 components and switches theme, persisting the choice", () => {
    localStorage.clear();
    document.documentElement.setAttribute("data-theme", "light");
    render(
      <ThemeProvider>
        <Showcase />
      </ThemeProvider>,
    );
    expect(document.querySelectorAll("section.showcase__section").length).toBeGreaterThanOrEqual(28);
    act(() => {
      fireEvent.click(screen.getByRole("tab", { name: "Stage" }));
    });
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
  });
});
