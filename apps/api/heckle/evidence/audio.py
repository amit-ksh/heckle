"""Measure speech on Twilio's inbound (agent) and outbound (heckler) tracks."""

import shutil
import subprocess
import sys
import wave
from array import array
from dataclasses import dataclass
from importlib import import_module
from io import BytesIO
from statistics import median

from heckle.api.schemas import Speaker
from heckle.judge.analysis import AudioSpan, Turn, response_latencies
from heckle.judge.metrics import percentile

FRAME_MS = 20
SNIPPET_PAD_MS = 1500
SPEAKERS: tuple[Speaker, Speaker] = ("agent", "heckler")


@dataclass
class Recording:
    sample_rate: int
    tracks: tuple[array[int], array[int]]
    channels: int = 2

    @property
    def duration_ms(self) -> int:
        return len(self.tracks[0]) * 1000 // self.sample_rate

    def snippet(self, start_ms: int, end_ms: int) -> bytes:
        start = start_ms * self.sample_rate // 1000
        end = end_ms * self.sample_rate // 1000
        agent, heckler = self.tracks
        mixed = array(
            "h", ((a + h) // 2 for a, h in zip(agent[start:end], heckler[start:end], strict=True))
        )
        output = BytesIO()
        with wave.open(output, "wb") as file:
            file.setparams((1, 2, self.sample_rate, 0, "NONE", "not compressed"))
            if sys.byteorder == "big":
                mixed.byteswap()
            file.writeframes(mixed.tobytes())
        return output.getvalue()


def read_wav(data: bytes, *, allow_mono: bool = False, input_format: str = "wav") -> Recording:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg and input_format != "wav":
        raise ValueError("MP3 decoding requires ffmpeg")
    if ffmpeg:
        try:
            data = subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    input_format,
                    "-i",
                    "pipe:0",
                    "-c:a",
                    "pcm_s16le",
                    "-f",
                    "wav",
                    "pipe:1",
                ],
                input=data,
                capture_output=True,
                check=True,
                timeout=20,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            if input_format != "wav":
                raise ValueError("The audio could not be decoded") from None
    with wave.open(BytesIO(data), "rb") as file:
        channels = file.getnchannels()
        if channels not in ((1, 2) if allow_mono else (2,)) or file.getsampwidth() != 2:
            raise ValueError("Expected a dual-channel 16-bit PCM WAV")
        rate = file.getframerate()
        samples = array("h")
        frames = file.readframes(file.getnframes())
        if len(frames) % (channels * 2):
            raise ValueError("The WAV has an incomplete frame")
        samples.frombytes(frames)
        if sys.byteorder == "big":
            samples.byteswap()
        if not samples:
            raise ValueError("The WAV has no complete frames")
        tracks = (samples, samples) if channels == 1 else (samples[::2], samples[1::2])
        return Recording(rate, tracks, channels)


def speech_segments(samples: array[int], rate: int) -> list[AudioSpan]:
    try:
        vad = import_module("webrtcvad").Vad(2) if rate in (8000, 16000, 32000, 48000) else None
    except ImportError:
        vad = None
    frame_size = max(1, rate * FRAME_MS // 1000)
    spans: list[AudioSpan] = []
    start: int | None = None
    end = 0
    for index in range(0, len(samples), frame_size):
        frame = samples[index : index + frame_size]
        if vad is not None and len(frame) == frame_size:
            if sys.byteorder == "big":
                frame.byteswap()
            active = vad.is_speech(frame.tobytes(), rate)
        else:
            active = sum(sample * sample for sample in frame) >= len(frame) * 350**2
        frame_start = index * 1000 // rate
        if not active:
            continue
        if start is not None and frame_start - end > 120:
            if end - start >= 60:
                spans.append(AudioSpan(start_ms=start, end_ms=end))
            start = None
        if start is None:
            start = frame_start
        end = (index + len(frame)) * 1000 // rate
    if start is not None and end - start >= 60:
        spans.append(AudioSpan(start_ms=start, end_ms=end))
    return spans


def audio_metrics(segments: dict[Speaker, list[AudioSpan]], duration_ms: int) -> dict[str, object]:
    turns = sorted(
        (
            Turn(id="", speaker=speaker, text="", **span.model_dump())
            for speaker, spans in segments.items()
            for span in spans
        ),
        key=lambda turn: turn.start_ms,
    )
    lags = response_latencies(turns)
    result: dict[str, object] = {}
    for speaker, samples in lags.items():
        result[f"{speaker}_latency_p50_ms"] = round(median(samples)) if samples else None
        result[f"{speaker}_latency_p95_ms"] = percentile(samples, 0.95)
    overlaps = []
    silences = []
    interrupts = dict.fromkeys(SPEAKERS, 0)
    totals = dict.fromkeys(SPEAKERS, 0)
    spoken_until = 0
    for agent in segments["agent"]:
        for heckler in segments["heckler"]:
            start, end = max(agent.start_ms, heckler.start_ms), min(agent.end_ms, heckler.end_ms)
            if start < end:
                overlaps.append(AudioSpan(start_ms=start, end_ms=end).model_dump())
                if agent.start_ms != heckler.start_ms:
                    starts_second: Speaker = (
                        "agent" if agent.start_ms > heckler.start_ms else "heckler"
                    )
                    interrupts[starts_second] += 1
    for turn in turns:
        if turn.start_ms - spoken_until > 3000:
            silences.append(AudioSpan(start_ms=spoken_until, end_ms=turn.start_ms).model_dump())
        spoken_until = max(spoken_until, turn.end_ms)
        totals[turn.speaker] += turn.end_ms - turn.start_ms
    if duration_ms - spoken_until > 3000:
        silences.append(AudioSpan(start_ms=spoken_until, end_ms=duration_ms).model_dump())
    total_speech = sum(totals.values())
    return result | {
        "latency_p50_ms": result["agent_latency_p50_ms"],
        "latency_p95_ms": result["agent_latency_p95_ms"],
        "overlap_count": len(overlaps),
        "overlaps": overlaps,
        "talk_over_ms": sum(span["end_ms"] - span["start_ms"] for span in overlaps),
        "interruptions": interrupts,
        "silences": silences,
        "longest_silence_ms": max(
            (span["end_ms"] - span["start_ms"] for span in silences), default=None
        ),
        "talk_ratio": {speaker: duration / total_speech for speaker, duration in totals.items()}
        if total_speech
        else None,
    }


def align_turns(
    turns: list[Turn], segments: dict[Speaker, list[AudioSpan]], recording_offset_ms: int
) -> dict[str, AudioSpan]:
    aligned: dict[str, AudioSpan] = {}
    for speaker, spans in segments.items():
        remaining = spans[:]
        ordered = sorted(
            (turn for turn in turns if turn.speaker == speaker), key=lambda t: t.start_ms
        )
        # Agent prompts arrive after STT; heckler tokens are logged before TTS playback.
        anchors = [
            (turn.end_ms if speaker == "agent" else turn.start_ms) + recording_offset_ms
            for turn in ordered
        ]
        for index, (turn, anchor) in enumerate(zip(ordered, anchors, strict=True)):
            next_anchor = anchors[index + 1] if index + 1 < len(anchors) else None
            candidates = []
            for position, span in enumerate(remaining):
                observed = span.end_ms if speaker == "agent" else span.start_ms
                distance = abs(observed - anchor)
                if distance <= 1800 and (
                    next_anchor is None or distance <= abs(observed - next_anchor)
                ):
                    candidates.append((distance, position))
            if not candidates:
                continue
            _, position = min(candidates)
            span = remaining[position]
            start, end = span.start_ms, span.end_ms
            if speaker == "agent":
                expected_start = end - (turn.end_ms - turn.start_ms)
                for earlier in reversed(remaining[:position]):
                    if earlier.start_ms < expected_start - 120:
                        break
                    start = earlier.start_ms
            aligned[turn.id] = AudioSpan(start_ms=start, end_ms=end)
            remaining = remaining[position + 1 :]
    return aligned
