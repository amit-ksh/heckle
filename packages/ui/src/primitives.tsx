import type {
  BadgeProps,
  ButtonProps,
  EyebrowProps,
  FrameProps,
  HecklerCardProps,
  LiveStatusProps,
  MeterProps,
  NumberedCardProps,
  SeverityProps,
  SkeletonProps,
  TranscriptTurnProps,
} from "./types";
import { Icon } from "./icon";
import { Waveform } from "./waveform";
import { cx } from "./utils";

/* Server-safe building blocks: no hooks, no browser APIs. */

export function Meter({ label, color, className }: MeterProps) {
  return (
    <span className={cx("hk-meter", className)} role="status" aria-label={label || "Loading"} style={color ? { color } : undefined}>
      <i />
      <i />
      <i />
      <i />
    </span>
  );
}

export function Button({
  variant = "secondary",
  size = "m",
  icon,
  iconRight,
  arrow,
  loading,
  children,
  className,
  ...props
}: ButtonProps) {
  const classes = cx("hk-btn", `hk-btn--${variant}`, `hk-btn--${size}`, loading && "is-loading", className);
  const inner = (
    <>
      {loading ? <Meter label="Working" /> : null}
      {icon ? (
        <span style={{ display: "inline-flex" }}>
          <Icon name={icon} />
        </span>
      ) : null}
      <span>{children}</span>
      {iconRight ? (
        <span style={{ display: "inline-flex" }}>
          <Icon name={iconRight} />
        </span>
      ) : null}
      {arrow ? (
        <span className="hk-btn__arrow" style={{ display: "inline-flex" }}>
          <Icon name="arrow" />
        </span>
      ) : null}
    </>
  );
  if (props.href !== undefined) {
    const { as: As = "a", href, ...anchor } = props;
    return (
      <As {...anchor} href={href} className={classes} style={{ textDecoration: "none", ...anchor.style }} aria-busy={loading ? true : undefined}>
        {inner}
      </As>
    );
  }
  const { type = "button", as: _as, href: _href, ...rest } = props;
  void _as;
  void _href;
  return (
    <button type={type} {...rest} className={classes} aria-busy={loading ? true : undefined}>
      {inner}
    </button>
  );
}

export function Badge({ tone = "neutral", icon, children, className }: BadgeProps) {
  return (
    <span className={cx("hk-badge", `hk-badge--${tone}`, className)}>
      {icon ? <Icon name={icon} size={14} strokeWidth={2} /> : null}
      {children}
    </span>
  );
}

const SEV_COUNT = { critical: 4, high: 3, medium: 2, low: 1 } as const;

export function Severity({ level = "low" }: SeverityProps) {
  const n = SEV_COUNT[level] ?? 1;
  return (
    <span className={`hk-sev hk-sev--${level}`} title={`Severity: ${level}`}>
      <span className="hk-sev__bars" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <i key={i} className={i < n ? "on" : ""} />
        ))}
      </span>
      {level.toUpperCase()}
    </span>
  );
}

export const LIVE_LABELS: Record<LiveStatusProps["state"], string> = {
  queued: "Queued",
  dialing: "Dialing",
  "in-call": "In call",
  judging: "Judging",
  done: "Done",
  "no-answer": "No answer",
  "couldnt-connect": "Couldn't connect",
  "timed-out": "Timed out",
  cancelled: "Cancelled",
};

export function LiveStatus({ state = "queued", children }: LiveStatusProps) {
  return (
    <span className={`hk-live hk-live--${state}`} role="status">
      <i className="hk-live__dot" aria-hidden="true" />
      {children || LIVE_LABELS[state] || state}
    </span>
  );
}

export function Eyebrow({ index, children, className }: EyebrowProps) {
  return (
    <div className={cx("hk-eyebrow", className)}>
      {index ? <span className="hk-eyebrow__n">{index}</span> : null}
      <span>{children}</span>
    </div>
  );
}

export function Frame({ tone, stipple, stipplePosition = "right", ticks = true, bare, label, labelIndex, style, className, children }: FrameProps) {
  return (
    <div className={cx("hk-frame", tone === "night" && "hk-frame--night", bare && "hk-frame--bare", className)} style={style}>
      {stipple ? <div className={cx("hk-stipple", stipplePosition === "top" && "hk-stipple--top")} aria-hidden="true" /> : null}
      {ticks ? (
        <>
          <i className="hk-tick hk-tick--tl" />
          <i className="hk-tick hk-tick--tr" />
          <i className="hk-tick hk-tick--bl" />
          <i className="hk-tick hk-tick--br" />
        </>
      ) : null}
      {label ? (
        <div className="hk-frame__label">
          <Eyebrow index={labelIndex}>{label}</Eyebrow>
        </div>
      ) : null}
      {children}
    </div>
  );
}

export function NumberedCard({ index, eyebrow, icon, title, meta, flat, className, children }: NumberedCardProps) {
  return (
    <div className={cx("hk-ncard", flat && "hk-ncard--flat", className)}>
      <Eyebrow index={index}>{eyebrow || ""}</Eyebrow>
      {icon ? (
        <div style={{ color: "var(--ink)" }}>
          <Icon name={icon} size={28} strokeWidth={1.5} />
        </div>
      ) : null}
      <h3 className="hk-ncard__title">{title}</h3>
      {children ? <p className="hk-ncard__body">{children}</p> : null}
      {meta ? <div className="hk-ncard__meta">{meta}</div> : null}
    </div>
  );
}

export function TranscriptTurn({ speaker = "agent", name, time, flagged, note, noteKind, className, children }: TranscriptTurnProps) {
  return (
    <div className={cx("hk-turn", `hk-turn--${speaker}`, flagged && "is-flagged", className)}>
      <div className="hk-turn__meta">
        <span className="hk-turn__time">{time}</span>
        <span className="hk-turn__who">{name || (speaker === "heckler" ? "Heckler" : "Agent")}</span>
      </div>
      <div className="hk-turn__text">
        {children}
        {note ? <span className={cx("hk-turn__note", noteKind === "truth" && "hk-turn__note--truth")}>{note}</span> : null}
      </div>
    </div>
  );
}

export function HecklerCard({ index, name, attitude, traits, tests, seed = 5, className }: HecklerCardProps) {
  return (
    <div className={cx("hk-heckler", className)}>
      <div className="hk-heckler__top">
        <Eyebrow index={index}>Heckler</Eyebrow>
        <span style={{ width: "72px", display: "flex" }}>
          <Waveform bars={18} height={18} seed={seed} label={`${name} voice signature`} />
        </span>
      </div>
      <h3 className="hk-heckler__name">{name}</h3>
      {attitude ? <p className="hk-heckler__att">{attitude}</p> : null}
      {traits ? (
        <div className="hk-heckler__traits">
          {traits.map((t) => (
            <span key={t} className="hk-chip">
              {t}
            </span>
          ))}
        </div>
      ) : null}
      {tests ? (
        <div className="hk-heckler__tests">
          <b>Tests: </b>
          {tests}
        </div>
      ) : null}
    </div>
  );
}

export function Skeleton({ width = "100%", height = 12, className }: SkeletonProps) {
  return <span className={cx("hk-skel", className)} style={{ width, height: `${height}px` }} aria-hidden="true" />;
}
