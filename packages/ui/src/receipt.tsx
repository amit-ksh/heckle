import type { FixCompareProps, FixSide, ReceiptProps } from "./types";
import { Highlight } from "./highlight";
import { Icon } from "./icon";
import { Eyebrow, Severity } from "./primitives";
import { Verdict } from "./verdict";
import { Waveform } from "./waveform";
import { cx } from "./utils";

export function Receipt({ index, eyebrow, outcome, severity, claim, speaker, speakerIcon = "mic", time, reason, evidence, audio, actions, animate, className }: ReceiptProps) {
  const contradicted = outcome === "contradicted" || outcome === "fail";
  return (
    <article className={cx("hk-receipt", className)}>
      <header className="hk-receipt__head">
        <Eyebrow index={index}>{eyebrow || "Receipt"}</Eyebrow>
        <div className="hk-receipt__tags">
          {severity ? <Severity level={severity} /> : null}
          <Verdict outcome={outcome} animate={animate} delay={0.5} />
        </div>
      </header>
      <blockquote className="hk-receipt__claim">
        {"“"}
        <Highlight tone={contradicted ? "fail" : undefined} sweep={animate}>
          {claim}
        </Highlight>
        {"”"}
      </blockquote>
      <div className="hk-receipt__at">
        <Icon name={speakerIcon} size={14} />
        {`${speaker || "Agent"} · ${time || ""}`}
      </div>
      {reason ? <p className="hk-receipt__reason">{reason}</p> : null}
      {evidence ? (
        <ol className="hk-receipt__evidence" aria-label="Evidence">
          {evidence.map((e, i) => (
            <li key={i}>
              <span className="hk-mono">{e.time}</span>
              <span className="hk-receipt__who">{e.who}</span>
              <span>{e.text}</span>
            </li>
          ))}
        </ol>
      ) : null}
      {audio ? <Waveform controls height={28} bars={56} {...audio} /> : null}
      {actions ? <footer className="hk-receipt__foot">{actions}</footer> : null}
    </article>
  );
}

export function FixCompare({ before, after, result = "fix-verified", note, animate, className }: FixCompareProps) {
  function side(s: FixSide, cls: string, title: string) {
    return (
      <div className={cx("hk-fix__side", cls)}>
        <div className="hk-row" style={{ justifyContent: "space-between" }}>
          <Eyebrow>{`${title} · ${s.version || ""}`}</Eyebrow>
          <Verdict outcome={s.outcome} animate={animate && cls === "hk-fix__side--after"} delay={0.3} />
        </div>
        <p className="hk-fix__quote">
          {"“"}
          <Highlight tone={s.outcome === "contradicted" || s.outcome === "fail" ? "fail" : undefined}>{s.quote}</Highlight>
          {"”"}
        </p>
        <span className="hk-mono">{s.time}</span>
      </div>
    );
  }
  return (
    <div className={cx("hk-fix", className)}>
      {side(before ?? ({} as FixSide), "hk-fix__side--before", "Before")}
      <div className="hk-fix__arrow" aria-hidden="true">
        <Icon name="arrow" size={18} />
      </div>
      {side(after ?? ({} as FixSide), "hk-fix__side--after", "After")}
      <div className="hk-fix__foot">
        <span className="hk-mono">{note || "Same scenario, same heckler"}</span>
        <Verdict outcome={result} size="l" animate={animate} delay={0.6} />
      </div>
    </div>
  );
}
