"use client";

import { Button, Waveform, type WaveformMarker } from "@heckle/ui";
import { clock } from "@/components/runs/format";

export interface MarkerLink extends WaveformMarker {
  id: string;
  label: string;
  /** What activating the marker does. */
  kind: "receipt" | "truth";
  targetId: string;
  atMs: number;
}

interface Props {
  durationMs: number;
  progress: number;
  playing: boolean;
  /** Bumped on every external seek so the waveform remounts at the new position. */
  seekKey: number;
  markers: MarkerLink[];
  hasAudio: boolean;
  compact?: boolean;
  onSeek: (progress: number) => void;
  onPlayingChange: (playing: boolean) => void;
  onMarker: (m: MarkerLink) => void;
}

/** Dual-channel waveform with playback controls plus keyboard-reachable marker links. */
export function Player({ durationMs, progress, playing, seekKey, markers, hasAudio, compact, onSeek, onPlayingChange, onMarker }: Props) {
  return (
    <div className="player">
      <Waveform
        key={seekKey}
        dual
        controls
        bars={compact ? 72 : 110}
        seed={9}
        height={compact ? 40 : 56}
        duration={Math.max(1, durationMs / 1000)}
        speed={1}
        progress={progress}
        playing={playing}
        markers={markers.map(({ at, tone, label }) => ({ at, tone, label }))}
        label="Call audio, agent and heckler channels"
        onSeek={onSeek}
        onPlayingChange={onPlayingChange}
      />
      {markers.length ? (
        <ul className="player__markers" aria-label="Waveform markers">
          {markers.map((m) => (
            <li key={m.id}>
              <Button size="s" variant="ghost" icon="flag" onClick={() => onMarker(m)} data-marker={m.kind}>
                {`${m.label} ${clock(m.atMs)}`}
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {hasAudio ? null : (
        <p className="player__note hk-mono">Simulated call: no recording, so the waveform is illustrative and plays without sound.</p>
      )}
    </div>
  );
}
