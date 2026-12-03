"use client";

import { useGSAP } from "@gsap/react";
import { useEffect, useRef, useState } from "react";
import type { WaveformProps } from "./types";
import { Icon } from "./icon";
import { gsap, prefersReducedMotion } from "./motion";
import { cx } from "./utils";

function seeded(n: number, seed: number): number[] {
  const out: number[] = [];
  let x = seed * 9973;
  for (let i = 0; i < n; i++) {
    x = (x * 9301 + 49297) % 233280;
    const r = x / 233280;
    const env = 0.35 + 0.65 * Math.abs(Math.sin((i / n) * Math.PI * 3 + seed));
    out.push(Math.max(0.12, Math.min(1, r * env + 0.08)));
  }
  return out;
}

function fmt(s: number): string {
  const t = Math.max(0, Math.round(s));
  const m = Math.floor(t / 60);
  const r = t % 60;
  return `${m < 10 ? "0" : ""}${m}:${r < 10 ? "0" : ""}${r}`;
}

export interface WaveformExtraProps {
  /** Called when playback starts or stops. */
  onPlayingChange?: (playing: boolean) => void;
  /** Called when the user seeks (click or arrow keys on the wave) with a 0..1 position. */
  onSeek?: (progress: number) => void;
}

export function Waveform({
  bars = 64,
  values,
  seed = 3,
  height = 40,
  progress,
  markers,
  controls,
  duration = 180,
  dual,
  playing: playingProp,
  speed = 12,
  label,
  onPlayingChange,
  onSeek,
}: WaveformProps & WaveformExtraProps) {
  const vals = values ?? seeded(bars, seed);
  const n = bars;
  const [prog, setProg] = useState(progress ?? 0);
  const [playing, setPlaying] = useState(!!playingProp);
  const [seekTick, setSeekTick] = useState(0);
  const progRef = useRef(prog);
  const root = useRef<HTMLDivElement>(null);
  progRef.current = prog;

  useEffect(() => {
    if (progress !== undefined) setProg(progress);
  }, [progress]);
  useEffect(() => {
    if (playingProp !== undefined) setPlaying(playingProp);
  }, [playingProp]);

  useGSAP(
    () => {
      if (!playing || prefersReducedMotion()) return;
      const o = { v: progRef.current };
      gsap.to(o, {
        v: 1,
        duration: (duration * (1 - o.v)) / speed,
        ease: "none",
        onUpdate: () => setProg(o.v),
        onComplete: () => {
          setPlaying(false);
          setProg(0);
          onPlayingChange?.(false);
        },
      });
    },
    { scope: root, dependencies: [playing, seekTick, duration, speed], revertOnUpdate: true },
  );

  function seek(p: number) {
    const v = Math.max(0, Math.min(1, p));
    setProg(v);
    setSeekTick((t) => t + 1);
    onSeek?.(v);
  }

  const wave = (
    <div
      className={cx("hk-wave", dual && "hk-wave--dual")}
      style={{ height: `${height}px` }}
      role={controls ? "slider" : "img"}
      aria-label={label || "Call audio"}
      tabIndex={controls ? 0 : undefined}
      aria-valuemin={controls ? 0 : undefined}
      aria-valuemax={controls ? 100 : undefined}
      aria-valuenow={controls ? Math.round(prog * 100) : undefined}
      aria-valuetext={controls ? `${fmt(prog * duration)} of ${fmt(duration)}` : undefined}
      onClick={
        controls
          ? (e) => {
              const r = e.currentTarget.getBoundingClientRect();
              if (r.width > 0) seek((e.clientX - r.left) / r.width);
            }
          : undefined
      }
      onKeyDown={
        controls
          ? (e) => {
              if (e.key === "ArrowRight") seek(prog + 0.05);
              else if (e.key === "ArrowLeft") seek(prog - 0.05);
              else return;
              e.preventDefault();
            }
          : undefined
      }
    >
      {vals.map((v, i) => {
        const heck = dual && Math.floor(i / 6) % 2 === 1;
        return <i key={i} className={cx(i / n < prog && "is-played", heck && "is-heckler")} style={{ height: `${Math.round(v * 100)}%` }} />;
      })}
      {(markers || []).map((m, i) => (
        <span key={`m${i}`} className={`hk-wave__marker hk-wave__marker--${m.tone || "fail"}`} style={{ left: `${m.at * 100}%` }} title={m.label} />
      ))}
      {prog > 0 ? <span className="hk-wave__head" style={{ left: `${prog * 100}%` }} /> : null}
    </div>
  );

  if (!controls) return <div ref={root} style={{ display: "contents" }}>{wave}</div>;
  return (
    <div ref={root} className="hk-wave-wrap">
      <button
        type="button"
        className="hk-wave__play"
        aria-label={playing ? "Pause" : "Play"}
        onClick={() => {
          setPlaying(!playing);
          onPlayingChange?.(!playing);
        }}
      >
        <Icon name={playing ? "pause" : "play"} size={16} strokeWidth={2} />
      </button>
      <span className="hk-wave__time">{fmt(prog * duration)}</span>
      {wave}
      <span className="hk-wave__time">{fmt(duration)}</span>
    </div>
  );
}
