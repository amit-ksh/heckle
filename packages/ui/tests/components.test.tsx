import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as UI from "../src";
import type { Outcome } from "../src";
import { mockMatchMedia } from "./helpers";

const {
  Logo, LogoMark, Icon, Button, Badge, Verdict, Severity, LiveStatus, Eyebrow, Frame, NumberedCard, StatTile, Tabs, Field, TopNav, SideNav,
  Highlight, TranscriptTurn, Receipt, Waveform, VoiceOrb, HecklerCard, RunTable, FixCompare, Meter, Skeleton, BootLoader, CallLoader, JudgingLoader,
} = UI;

const row = { scenario: "Reschedule", heckler: "Pedant", status: "done" as const, verdict: "fail" as const, claims: "2 / 5", length: "03:12" };

const cases: Record<string, () => React.ReactElement> = {
  Logo: () => <Logo href="/" />,
  LogoMark: () => <LogoMark animate="intro" />,
  Icon: () => <Icon name="check" title="ok" />,
  Button: () => <Button variant="primary" icon="plus" arrow>Go</Button>,
  Badge: () => <Badge tone="lime" icon="check">v3</Badge>,
  Verdict: () => <Verdict outcome="pass" />,
  Severity: () => <Severity level="high" />,
  LiveStatus: () => <LiveStatus state="in-call" />,
  Eyebrow: () => <Eyebrow index="001">Receipt</Eyebrow>,
  Frame: () => <Frame label="Stage" stipple tone="night">x</Frame>,
  NumberedCard: () => <NumberedCard index="001" eyebrow="Point" icon="phone" title="Point it">Body</NumberedCard>,
  StatTile: () => <StatTile label="Pass rate" value={82} unit="%" countUp />,
  Tabs: () => <Tabs label="v" items={[{ id: "a", label: "A" }, { id: "b", label: "B", count: 2 }]} />,
  Field: () => <Field label="Phone" hint="E.164" mono />,
  TopNav: () => <TopNav />,
  SideNav: () => <SideNav />,
  Highlight: () => <Highlight tone="fail" sweep>quote</Highlight>,
  TranscriptTurn: () => <TranscriptTurn speaker="heckler" time="00:12" flagged note="n">Hi</TranscriptTurn>,
  Receipt: () => <Receipt outcome="contradicted" severity="high" claim="You are booked" time="01:42" evidence={[{ time: "01:31", who: "Agent", text: "x" }]} audio={{ duration: 100 }} animate />,
  Waveform: () => <Waveform controls />,
  VoiceOrb: () => <VoiceOrb state="speaking" />,
  HecklerCard: () => <HecklerCard name="Pedant" traits={["precise"]} tests="Claims" />,
  RunTable: () => <RunTable rows={[row]} />,
  FixCompare: () => <FixCompare before={{ outcome: "contradicted", quote: "a" }} after={{ outcome: "consistent", quote: "b" }} animate />,
  Meter: () => <Meter />,
  Skeleton: () => <Skeleton />,
  BootLoader: () => <BootLoader />,
  CallLoader: () => <CallLoader />,
  JudgingLoader: () => <JudgingLoader />,
};

describe("all 29 components", () => {
  it("covers every exported component", () => {
    expect(Object.keys(cases)).toHaveLength(29);
  });

  for (const theme of ["light", "dark"]) {
    describe(`theme ${theme}`, () => {
      for (const [name, make] of Object.entries(cases)) {
        it(`${name} renders`, () => {
          document.documentElement.setAttribute("data-theme", theme);
          const { container } = render(make());
          expect(container.firstChild).not.toBeNull();
          expect(container.innerHTML).not.toMatch(/#[0-9a-f]{3,6}\b/i);
        });
      }
    });
  }
});

describe("Verdict", () => {
  const outcomes: Outcome[] = ["pass", "fail", "inconclusive", "consistent", "contradicted", "unverified", "fix-verified", "still-failing", "new-failure", "no-answer", "couldnt-connect"];
  it.each(outcomes)("%s renders an icon and a word", (o) => {
    const { container } = render(<Verdict outcome={o} />);
    const root = container.firstElementChild as HTMLElement;
    expect(root.querySelector("svg path")).not.toBeNull();
    expect(root.textContent?.trim().length).toBeGreaterThan(2);
  });
});

describe("callbacks", () => {
  it("Tabs works uncontrolled and fires onChange", () => {
    const onChange = vi.fn();
    render(<Tabs label="v" onChange={onChange} items={[{ id: "a", label: "A" }, { id: "b", label: "B" }]} />);
    fireEvent.click(screen.getByRole("tab", { name: "B" }));
    expect(onChange).toHaveBeenCalledWith("b");
    expect(screen.getByRole("tab", { name: "B" })).toHaveAttribute("aria-selected", "true");
  });
  it("Tabs works controlled", () => {
    render(<Tabs label="v" value="a" items={[{ id: "a", label: "A" }, { id: "b", label: "B" }]} />);
    fireEvent.click(screen.getByRole("tab", { name: "B" }));
    expect(screen.getByRole("tab", { name: "A" })).toHaveAttribute("aria-selected", "true");
  });
  it("RunTable fires onSelect on click and Enter", () => {
    const onSelect = vi.fn();
    render(<RunTable rows={[row]} onSelect={onSelect} />);
    const tr = screen.getAllByRole("row")[1];
    fireEvent.click(tr);
    fireEvent.keyDown(tr, { key: "Enter" });
    expect(onSelect).toHaveBeenCalledTimes(2);
  });
  it("Waveform play toggles and seek moves the slider", () => {
    const onSeek = vi.fn();
    render(<Waveform controls onSeek={onSeek} />);
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    expect(screen.getByRole("button", { name: "Pause" })).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("slider"), { key: "ArrowRight" });
    expect(onSeek).toHaveBeenCalled();
  });
  it("Button forwards native props and loading state", () => {
    const onClick = vi.fn();
    render(<Button loading onClick={onClick}>Save</Button>);
    const b = screen.getByRole("button");
    expect(b).toHaveAttribute("aria-busy", "true");
    fireEvent.click(b);
    expect(onClick).toHaveBeenCalled();
  });
  it("Field links label and flags errors", () => {
    render(<Field label="Phone" error="Bad number" />);
    expect(screen.getByLabelText(/Phone/)).toHaveAttribute("aria-invalid", "true");
  });
});

describe("reduced motion", () => {
  it("does not call GSAP and renders final states", async () => {
    const { default: gsap } = await import("gsap");
    mockMatchMedia(true);
    const spies = (["to", "from", "fromTo", "set", "timeline"] as const).map((m) => vi.spyOn(gsap, m));
    render(
      <>
        <LogoMark animate="intro" />
        <Verdict outcome="contradicted" animate />
        <StatTile label="Pass rate" value={82} unit="%" countUp />
        <VoiceOrb state="speaking" />
        <JudgingLoader />
        <BootLoader />
        <Waveform controls playing />
        <Highlight sweep>quoted</Highlight>
      </>,
    );
    for (const s of spies) expect(s).not.toHaveBeenCalled();
    expect(screen.getByText("82")).toBeInTheDocument();
    mockMatchMedia(false);
    spies.forEach((s) => s.mockRestore());
  });

  it("does call GSAP when motion is allowed", async () => {
    const { default: gsap } = await import("gsap");
    const spy = vi.spyOn(gsap, "from");
    render(<Verdict outcome="pass" animate />);
    expect(spy).toHaveBeenCalled();
    spy.mockRestore();
  });
});

describe("F3.0 follow-ups", () => {
  it("Button with href renders an anchor with button classes", () => {
    render(<Button href="/x" variant="primary">Go</Button>);
    const a = screen.getByRole("link", { name: "Go" });
    expect(a).toHaveAttribute("href", "/x");
    expect(a).toHaveClass("hk-btn", "hk-btn--primary");
  });
  it("TopNav takes link objects, cta/login hrefs and has a built-in menu", () => {
    render(<TopNav links={[{ label: "Docs", href: "/docs" }]} ctaHref="/get-heckled" loginHref="/sign-in" />);
    expect(screen.getAllByRole("link", { name: "Docs" })[0]).toHaveAttribute("href", "/docs");
    expect(screen.getByRole("link", { name: "Log in" })).toHaveAttribute("href", "/sign-in");
    expect(screen.getByRole("link", { name: "Get heckled" })).toHaveAttribute("href", "/get-heckled");
    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    expect(screen.getByRole("navigation", { name: "Menu" })).toBeInTheDocument();
  });
  it("Frame stipplePosition top adds the modifier class", () => {
    const { container } = render(<Frame stipple stipplePosition="top">x</Frame>);
    expect(container.querySelector(".hk-stipple--top")).not.toBeNull();
  });
  it("SideNav renders links with aria-current", () => {
    render(<SideNav active="agents" groups={[{ label: "Test", items: [{ id: "agents", label: "Agents", icon: "phone", href: "/agents" }] }]} />);
    expect(screen.getByRole("link", { name: "Agents" })).toHaveAttribute("aria-current", "page");
  });
});
