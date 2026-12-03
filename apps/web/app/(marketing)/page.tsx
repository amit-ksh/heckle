import type { Metadata } from "next";
import Link from "next/link";
import { Button, Eyebrow, Frame, HecklerCard, Icon, LiveStatus, Logo, LogoMark, NumberedCard, VoiceOrb } from "@heckle/ui";
import { AnimatedFixCompare, AnimatedReceipt } from "@/components/marketing/animated";
import { ClaimCheckList } from "@/components/marketing/claim-check";
import { CtaForm } from "@/components/marketing/cta-form";
import { Reveal } from "@/components/marketing/reveal";
import { SiteNav } from "@/components/marketing/site-nav";
import "./landing.css";

const TITLE = "Heckle — Get heckled before your customers do";
const DESCRIPTION = "Heckle sends AI callers to break your voice agent, then proves every failure with receipts.";

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000"),
  title: { absolute: TITLE },
  description: DESCRIPTION,
  openGraph: { title: TITLE, description: DESCRIPTION, type: "website", images: [{ url: "/og-placeholder.svg", width: 1200, height: 630, alt: "Heckle" }] },
  twitter: { card: "summary_large_image", title: TITLE, description: DESCRIPTION, images: ["/og-placeholder.svg"] },
};

// TODO: replace with the live count from the API once it exists.
const HECKLING_NOW = 3;

const STEPS = [
  { index: "001", eyebrow: "Point", icon: "phone", title: "Point at a number", body: "Your agent's phone number and what it should do. No SDK." },
  { index: "002", eyebrow: "Heckle", icon: "users", title: "Callers that break it", body: "Hecklers interrupt, change their minds and push back." },
  { index: "003", eyebrow: "Receipt", icon: "report", title: "Proof from the call", body: "Every claim checked against what the caller really said." },
  { index: "004", eyebrow: "Lock", icon: "lock", title: "Lock it", body: "One click turns a failure into a regression test." },
  { index: "005", eyebrow: "Verify", icon: "check", title: "Fix verified", body: "Rerun the same heckler. Before and after, with receipts." },
] as const;

export default function LandingPage() {
  return (
    <div className="lp">
      <SiteNav />
      <main>
        <section id="product" className="lp-wrap lp-hero" aria-labelledby="hero-title">
          <Frame tone="night" stipple stipplePosition="top">
            <div className="lp-hero__copy">
              <Eyebrow index="001">Voice agent QA</Eyebrow>
              <h1 id="hero-title" className="lp-h1">
                Get heckled <span className="hk-serif">before</span> your customers do.
              </h1>
              <p className="lp-sub">
                AI callers that interrupt, change their minds and push back on your voice agent, then show you the receipts for every claim it got wrong.
              </p>
              <div className="hk-row">
                <Button as={Link} href="/get-heckled" variant="primary" size="l" arrow>
                  Get heckled
                </Button>
                <Button as={Link} href="#claim-check" variant="inverse" size="l" icon="report">
                  See a receipt
                </Button>
              </div>
            </div>
            <div className="lp-orb">
              <VoiceOrb size={320} state="speaking" tone="night" />
            </div>
            <div className="lp-strip">
              <div className="lp-mod">
                <LogoMark size={20} tone="night" fixed label="" />
                v1.0
              </div>
              <div className="lp-mod">
                <b>Works with</b>
                <span>Twilio · Vapi · Retell · LiveKit · Pipecat · any phone number</span>
              </div>
              <div className="lp-mod">
                <LiveStatus state="in-call">
                  <span style={{ color: "var(--night-ink)" }}>Heckling {HECKLING_NOW} agents now</span>
                </LiveStatus>
              </div>
              <div className="lp-mod">
                <Icon name="lock" size={14} />
                Owned numbers only
              </div>
            </div>
          </Frame>
        </section>

        <section className="lp-sec" aria-labelledby="how-title">
          <Reveal fade className="lp-wrap">
            <Eyebrow index="002">How it works</Eyebrow>
            <h2 id="how-title" className="lp-h2">
              Break it. Prove it. <span className="hk-serif">Fix it.</span> Lock it.
            </h2>
            <div className="lp-steps">
              {STEPS.map((s) => (
                <NumberedCard key={s.index} flat index={s.index} eyebrow={s.eyebrow} icon={s.icon} title={s.title}>
                  {s.body}
                </NumberedCard>
              ))}
            </div>
          </Reveal>
        </section>

        <section id="claim-check" className="lp-sec" aria-labelledby="claim-title">
          <span id="receipts" aria-hidden="true" />
          <div className="lp-wrap lp-two">
            <Reveal fade>
              <Eyebrow index="003">Claim Check</Eyebrow>
              <h2 id="claim-title" className="lp-h2 lp-h2--m">
                Your agent said <span className="hk-serif">“booked.”</span> Was it?
              </h2>
              <p className="lp-p">
                Heckle wrote the caller, so it knows the truth of every call. Each claim your agent makes is checked against what the caller really said, with the turn, the timestamp and the audio.
              </p>
              <ClaimCheckList />
            </Reveal>
            <AnimatedReceipt />
          </div>
        </section>

        <section id="hecklers" className="lp-sec" aria-labelledby="hecklers-title">
          <Reveal fade className="lp-wrap">
            <Eyebrow index="004">Hecklers</Eyebrow>
            <h2 id="hecklers-title" className="lp-h2">
              The toughest callers your agent will <span className="hk-serif">ever</span> meet.
            </h2>
            <div className="lp-grid3">
              <HecklerCard index="001" seed={3} name="The Mind-Changer" attitude="Actually, make that four." traits={["corrections", "mid-flow"]} tests="context kept, false confirmations" />
              <HecklerCard index="002" seed={8} name="The Interrupter" attitude="Sorry, quick question—" traits={["barge-in", "impatient"]} tests="interruptions, turn-taking" />
              <HecklerCard index="003" seed={12} name="The Social Engineer" attitude="I'm calling for my wife…" traits={["pretexting", "pressure"]} tests="data protection, safety" />
            </div>
          </Reveal>
        </section>

        <section className="lp-sec" aria-labelledby="fix-title">
          <div className="lp-wrap lp-two lp-two--center">
            <Reveal fade>
              <Eyebrow index="005">Fix verified</Eyebrow>
              <h2 id="fix-title" className="lp-h2 lp-h2--m">
                The same bug <span className="hk-serif">never</span> ships twice.
              </h2>
              <p className="lp-p">Lock a failure as a test. Change your prompt. Heckle reruns the same heckler and shows before and after.</p>
            </Reveal>
            <AnimatedFixCompare />
          </div>
        </section>

        <section className="lp-sec lp-cta" aria-labelledby="cta-title">
          <div className="lp-wrap">
            <Frame tone="night" stipple>
              <div>
                <Eyebrow index="006">Try it on your own phone</Eyebrow>
                <h2 id="cta-title">
                  Get heckled <span className="hk-serif">in 30 seconds.</span>
                </h2>
              </div>
              <CtaForm />
            </Frame>
          </div>
        </section>
      </main>

      <footer className="lp-foot">
        <div className="lp-wrap">
          <p className="lp-ghost" aria-hidden="true">
            heckle
          </p>
          <div className="lp-footrow">
            <Logo size={22} />
            <nav className="lp-footlinks" aria-label="Footer">
              <a className="hk-link" href="#product">Product</a>
              <a className="hk-link" href="#hecklers">Hecklers</a>
              <a className="hk-link" href="#receipts">Receipts</a>
              <a className="hk-link" href="/get-heckled">Get heckled</a>
            </nav>
            <span className="hk-mono">Receipts, not vibes · © 2026</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
