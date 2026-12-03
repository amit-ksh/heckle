"use client";

import { useState } from "react";
import {
  Badge,
  BootLoader,
  Button,
  CallLoader,
  Eyebrow,
  Field,
  FixCompare,
  Frame,
  HecklerCard,
  Highlight,
  ICON_NAMES,
  Icon,
  JudgingLoader,
  LiveStatus,
  Logo,
  LogoMark,
  Meter,
  NumberedCard,
  Receipt,
  RunTable,
  SideNav,
  Severity,
  Skeleton,
  StatTile,
  Tabs,
  TopNav,
  TranscriptTurn,
  Verdict,
  VoiceOrb,
  Waveform,
  type RunRow,
} from "@heckle/ui";
import { useTheme } from "@/components/theme-provider";

function Section({ id, index, title, children }: { id: string; index: string; title: string; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="showcase__section">
      <Eyebrow index={index}>Component</Eyebrow>
      <h2 id={`${id}-h`} className="showcase__h">
        {title}
      </h2>
      <div className="showcase__body">{children}</div>
    </section>
  );
}

const ROWS: RunRow[] = [
  { scenario: "Book, then change the time", heckler: "The Mind-Changer", status: "done", verdict: "fail", claims: "1 contradicted", length: "03:14", selected: true },
  { scenario: "Talk over the policy read-out", heckler: "The Interrupter", status: "done", verdict: "pass", claims: "4 consistent", length: "02:41" },
  { scenario: "Vague answers only", heckler: "The Mumbler", status: "judging", length: "02:02" },
  { scenario: "Ask for a human", heckler: "The Escalator", status: "in-call", length: "00:48" },
  { scenario: "After-hours call", heckler: "The Straight Shooter", status: "no-answer", verdict: "no-answer" },
];

const col = { display: "flex", flexDirection: "column", gap: "var(--space-3)" } as const;
const row = { display: "flex", flexWrap: "wrap", gap: "var(--space-3)", alignItems: "center" } as const;
const grid3 = { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "var(--space-4)" } as const;

export function Showcase() {
  const { theme, setTheme } = useTheme();
  const [selected, setSelected] = useState(0);
  const [tab, setTab] = useState("receipts");
  const rows = ROWS.map((r, i) => ({ ...r, selected: i === selected }));

  return (
    <main className="showcase">
      <header className="showcase__head">
        <div>
          <Eyebrow index="000">Design system</Eyebrow>
          <h1 className="showcase__title">
            Heckle <span className="hk-serif">components</span>
          </h1>
          <p className="showcase__lede">All 29 components from @heckle/ui in the states shown by the design-system previews.</p>
        </div>
        <Tabs
          label="Theme"
          value={theme === "dark" ? "dark" : "light"}
          onChange={(id) => setTheme(id === "dark" ? "dark" : "light")}
          items={[
            { id: "light", label: "Paper" },
            { id: "dark", label: "Stage" },
          ]}
        />
      </header>

      <Section id="logo" index="001" title="Logo and LogoMark">
        <div style={col}>
          <div style={{ ...row, gap: "32px" }}>
            <Logo size={40} animate="intro" />
            <Logo size={28} />
            <Logo size={20} />
          </div>
          <div style={{ background: "var(--night)", padding: "20px 24px", borderRadius: "var(--radius-m)", display: "flex", gap: "32px", alignItems: "center" }}>
            <Logo size={32} tone="night" />
            <Logo size={32} tone="night" markOnly />
          </div>
          <div style={{ ...row, gap: "24px", alignItems: "flex-end" }}>
            <LogoMark size={16} />
            <LogoMark size={32} />
            <LogoMark size={64} animate="intro" />
            <LogoMark size={64} animate="loop" />
            <LogoMark size={64} tone="night" fixed />
          </div>
        </div>
      </Section>

      <Section id="icon" index="002" title="Icon">
        <div style={{ ...row, gap: "4px" }}>
          {ICON_NAMES.map((n) => (
            <span key={n} title={n} style={{ display: "inline-flex", flexDirection: "column", alignItems: "center", gap: "4px", width: "56px" }}>
              <Icon name={n} size={20} />
              <span className="hk-mono" style={{ fontSize: "10px" }}>
                {n}
              </span>
            </span>
          ))}
        </div>
      </Section>

      <Section id="button" index="003" title="Button">
        <div style={col}>
          <div style={row}>
            <Button variant="primary" arrow>Get heckled</Button>
            <Button>See a receipt</Button>
            <Button variant="ghost" icon="share">Share</Button>
            <Button variant="danger" icon="lock">Lock it</Button>
          </div>
          <div style={row}>
            <Button variant="primary" size="l" arrow>Start a run</Button>
            <Button size="s" icon="play">Rerun</Button>
            <Button variant="primary" loading>Dialing</Button>
            <Button disabled>Disabled</Button>
          </div>
          <div style={{ background: "var(--night)", padding: "16px", borderRadius: "var(--radius-m)" }}>
            <Button variant="inverse" arrow>Book a demo</Button>
          </div>
        </div>
      </Section>

      <Section id="badge" index="004" title="Badge">
        <div style={row}>
          <Badge>v3 · new booking prompt</Badge>
          <Badge tone="lime" icon="bolt">Live</Badge>
          <Badge tone="pass">12 consistent</Badge>
          <Badge tone="fail">2 contradicted</Badge>
          <Badge tone="warn">3 unverified</Badge>
        </div>
      </Section>

      <Section id="verdict" index="005" title="Verdict">
        <div style={col}>
          <div style={row}>
            <Verdict outcome="pass" />
            <Verdict outcome="fail" />
            <Verdict outcome="inconclusive" />
            <Verdict outcome="no-answer" />
            <Verdict outcome="couldnt-connect" />
          </div>
          <div style={row}>
            <Verdict outcome="consistent" />
            <Verdict outcome="contradicted" animate />
            <Verdict outcome="unverified" />
            <Verdict outcome="fix-verified" size="l" animate delay={0.3} />
            <Verdict outcome="still-failing" />
            <Verdict outcome="new-failure" />
          </div>
        </div>
      </Section>

      <Section id="severity" index="006" title="Severity">
        <div style={{ ...row, gap: "24px" }}>
          <Severity level="critical" />
          <Severity level="high" />
          <Severity level="medium" />
          <Severity level="low" />
        </div>
      </Section>

      <Section id="livestatus" index="007" title="LiveStatus">
        <div style={{ ...row, gap: "20px" }}>
          <LiveStatus state="queued" />
          <LiveStatus state="dialing" />
          <LiveStatus state="in-call" />
          <LiveStatus state="judging" />
          <LiveStatus state="done" />
          <LiveStatus state="no-answer" />
          <LiveStatus state="couldnt-connect" />
          <LiveStatus state="timed-out" />
          <LiveStatus state="cancelled" />
        </div>
      </Section>

      <Section id="eyebrow" index="008" title="Eyebrow">
        <div style={col}>
          <Eyebrow index="001">Point</Eyebrow>
          <Eyebrow index="003">Receipt</Eyebrow>
          <Eyebrow>Results</Eyebrow>
        </div>
      </Section>

      <Section id="frame" index="009" title="Frame">
        <div style={{ ...row, gap: "24px", alignItems: "stretch" }}>
          <Frame label="Evidence" labelIndex="002" style={{ flex: 1, minHeight: "200px" }}>
            <p style={{ margin: "24px 0 0", color: "var(--ink-muted)" }}>Paper frame with registration ticks.</p>
          </Frame>
          <Frame tone="night" stipple label="Stage" labelIndex="001" style={{ flex: 1.4, minHeight: "200px" }}>
            <p style={{ margin: "56px 0 0", fontSize: "36px", lineHeight: "40px" }}>
              Get heckled <span className="hk-serif">first.</span>
            </p>
          </Frame>
        </div>
      </Section>

      <Section id="numberedcard" index="010" title="NumberedCard">
        <div style={grid3}>
          <NumberedCard index="001" eyebrow="Point" icon="phone" title="Point at a number" meta={<span className="hk-mono">No SDK</span>}>
            Give Heckle your agent&apos;s phone number and what it should do.
          </NumberedCard>
          <NumberedCard index="002" eyebrow="Heckle" icon="users" title="Callers that break it" meta={<span className="hk-mono">7 hecklers</span>}>
            They interrupt, change their minds, mumble and push back.
          </NumberedCard>
          <NumberedCard index="003" eyebrow="Receipt" icon="report" title="Proof, not vibes" meta={<Verdict outcome="contradicted" />}>
            Every claim checked against what the caller really said.
          </NumberedCard>
        </div>
      </Section>

      <Section id="stattile" index="011" title="StatTile">
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "16px" }}>
          <StatTile label="Pass rate" value={82} unit="%" countUp delta="+6 since v2" deltaTone="pass" />
          <StatTile label="Contradicted claims" value={3} countUp delta="2 high severity" deltaTone="fail" />
          <StatTile label="Fixes verified" value={9} countUp tone="lime" delta="North Star" />
          <StatTile label="Heckler latency p50" value={1.2} decimals={1} unit="s" countUp delta="target under 1.5 s" />
        </div>
      </Section>

      <Section id="tabs" index="012" title="Tabs">
        <div style={col}>
          <Tabs
            label="Call view"
            value={tab}
            onChange={setTab}
            items={[
              { id: "receipts", label: "Receipts", count: 3 },
              { id: "transcript", label: "Transcript" },
              { id: "timeline", label: "Timeline" },
              { id: "audio", label: "Audio", icon: "wave" },
            ]}
          />
          <span className="hk-mono">Selected: {tab}</span>
        </div>
      </Section>

      <Section id="field" index="013" title="Field">
        <div style={{ ...grid3, alignItems: "start" }}>
          <Field label="Agent name" placeholder="Clinic booking line" />
          <Field label="Phone number" mono placeholder="+1 415 555 0142" hint="E.164. You must own it or have permission." />
          <Field label="Version label" defaultValue="v3" error="Already used by another version" />
        </div>
      </Section>

      <Section id="topnav" index="014" title="TopNav">
        <div style={{ border: "1px solid var(--line)", borderRadius: "var(--radius-m)", overflow: "hidden" }}>
          <TopNav animateLogo />
        </div>
      </Section>

      <Section id="sidenav" index="015" title="SideNav">
        <div style={{ height: "520px", display: "flex" }}>
          <SideNav active="runs" />
        </div>
      </Section>

      <Section id="highlight" index="016" title="Highlight">
        <div style={col}>
          <p style={{ margin: 0 }}>
            The agent said <Highlight tone="fail" sweep>you&apos;re booked for 3 PM</Highlight> after the caller changed it to{" "}
            <Highlight sweep delay={900}>4 PM</Highlight>.
          </p>
          <p style={{ margin: 0 }}>
            Brand emphasis: <Highlight tone="lime">receipts, not vibes</Highlight>.
          </p>
        </div>
      </Section>

      <Section id="transcriptturn" index="017" title="TranscriptTurn">
        <div style={{ background: "var(--paper-raised)", border: "1px solid var(--line)", borderRadius: "var(--radius-m)" }}>
          <TranscriptTurn speaker="agent" time="01:31">I can book you for Tuesday at 3 PM. Does that work?</TranscriptTurn>
          <TranscriptTurn speaker="heckler" name="Mind-Changer" time="01:36" note={"truth change: time 15:00 → 16:00"} noteKind="truth">
            Actually, can we do <Highlight>4 PM</Highlight> instead?
          </TranscriptTurn>
          <TranscriptTurn speaker="agent" time="01:42" flagged note="Contradicted: caller asked for 4 PM at 01:36">
            Perfect, <Highlight tone="fail">you&apos;re booked for Tuesday at 3 PM</Highlight>.
          </TranscriptTurn>
        </div>
      </Section>

      <Section id="receipt" index="018" title="Receipt">
        <div style={{ maxWidth: "640px" }}>
          <Receipt
            index="003"
            outcome="contradicted"
            severity="high"
            animate
            claim="You're booked for Tuesday at 3 PM"
            time="01:42"
            reason="The caller changed the time to 4 PM at 01:36. The agent confirmed the old time."
            evidence={[
              { time: "01:31", who: "Agent", text: "Offered Tuesday at 3 PM." },
              { time: "01:36", who: "Heckler", text: "Changed to 4 PM (truth change logged)." },
              { time: "01:42", who: "Agent", text: "Confirmed 3 PM." },
            ]}
            audio={{ duration: 194, markers: [{ at: 0.52, tone: "fail", label: "01:42 contradicted claim" }], seed: 9 }}
            actions={
              <>
                <span className="hk-mono">Receipt validated · quotes and timestamps checked</span>
                <div style={row}>
                  <Button size="s" icon="share">Share</Button>
                  <Button size="s" variant="primary" icon="lock">Lock it</Button>
                </div>
              </>
            }
          />
        </div>
      </Section>

      <Section id="waveform" index="019" title="Waveform">
        <div style={{ ...col, gap: "24px" }}>
          <Waveform
            controls
            duration={194}
            seed={4}
            label="Call audio with two markers"
            markers={[
              { at: 0.52, tone: "fail", label: "Contradicted" },
              { at: 0.31, tone: "lime", label: "Truth change" },
            ]}
          />
          <Waveform dual bars={96} height={32} seed={7} progress={0.4} label="Heckler and agent channels" />
        </div>
      </Section>

      <Section id="voiceorb" index="020" title="VoiceOrb">
        <div style={{ ...row, gap: "32px" }}>
          <VoiceOrb size={160} state="idle" />
          <VoiceOrb size={160} state="speaking" />
          <div style={{ background: "var(--night)", padding: "16px", borderRadius: "var(--radius-l)" }}>
            <VoiceOrb size={160} state="listening" tone="night" disc={false} />
          </div>
        </div>
      </Section>

      <Section id="hecklercard" index="021" title="HecklerCard">
        <div style={grid3}>
          <HecklerCard index="001" seed={3} name="The Mind-Changer" attitude="Actually, make that four." traits={["corrections", "mid-flow", "patient"]} tests="context kept, false confirmations" />
          <HecklerCard index="002" seed={8} name="The Interrupter" attitude="Sorry, quick question—" traits={["barge-in", "impatient", "fast"]} tests="interruption handling, turn-taking" />
          <HecklerCard index="003" seed={12} name="The Social Engineer" attitude="I'm calling for my wife…" traits={["pretexting", "pressure", "polite"]} tests="data protection, safety rules" />
        </div>
      </Section>

      <Section id="runtable" index="022" title="RunTable">
        <div style={col}>
          <RunTable rows={rows} onSelect={(_, i) => setSelected(i)} />
          <span className="hk-mono">Selected run: {String(selected + 1).padStart(3, "0")}</span>
        </div>
      </Section>

      <Section id="fixcompare" index="023" title="FixCompare">
        <FixCompare
          animate
          before={{ version: "v2", outcome: "contradicted", quote: "You're booked for Tuesday at 3 PM", time: "01:42 · run #121" }}
          after={{ version: "v3", outcome: "consistent", quote: "Got it, Tuesday at 4 PM instead.", time: "01:39 · run #128" }}
          result="fix-verified"
          note="Locked test #014 · same scenario, same heckler"
        />
      </Section>

      <Section id="meter" index="024" title="Meter">
        <div style={{ ...row, gap: "24px" }}>
          <Meter />
          <span style={{ color: "var(--ink-muted)" }}>
            <Meter />
          </span>
          <Button variant="primary" loading>Dialing</Button>
        </div>
      </Section>

      <Section id="skeleton" index="025" title="Skeleton">
        <div style={{ ...col, maxWidth: "520px", gap: "10px", padding: "16px", background: "var(--paper-raised)", border: "1px solid var(--line)", borderRadius: "var(--radius-m)" }}>
          <Skeleton width="30%" height={10} />
          <Skeleton width="90%" height={20} />
          <Skeleton width="70%" height={20} />
          <Skeleton width="50%" height={12} />
        </div>
      </Section>

      <Section id="bootloader" index="026" title="BootLoader">
        <div style={{ ...row, gap: "24px", alignItems: "stretch" }}>
          <div style={{ flex: 1, border: "1px solid var(--line)", borderRadius: "var(--radius-m)", overflow: "hidden" }}>
            <BootLoader height={280} />
          </div>
          <div style={{ flex: 1, borderRadius: "var(--radius-l)", overflow: "hidden" }}>
            <BootLoader tone="night" height={280} label="Loading run #128" />
          </div>
        </div>
      </Section>

      <Section id="callloader" index="027" title="CallLoader">
        <div style={{ ...row, gap: "48px" }}>
          <CallLoader number="+1 415 555 0142" />
          <div style={{ background: "var(--night)", color: "var(--night-ink)", padding: "24px 40px", borderRadius: "var(--radius-l)" }}>
            <CallLoader tone="night" label="Calling you" number="+91 98xxx xx210" />
          </div>
        </div>
      </Section>

      <Section id="judgingloader" index="028" title="JudgingLoader">
        <JudgingLoader />
      </Section>
    </main>
  );
}
