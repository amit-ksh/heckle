"""Store completed dual-channel Twilio recordings in the private bucket."""

import asyncio
import wave
from typing import Any

from arq import Retry
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, WorkspaceScopedRepository
from heckle.evidence.audio import SPEAKERS, Recording, audio_metrics, read_wav, speech_segments
from heckle.storage import put_audio
from heckle.telephony.provider import TwilioTelephony


def analyse_recording(audio: bytes, started_at: str | None) -> dict[str, Any]:
    try:
        recording = read_wav(audio)
    except (ValueError, EOFError, wave.Error):
        return {"evidence_timing": "relay_events", "evidence_timing_reason": "invalid_recording"}
    return recording_metrics(recording, started_at)


def recording_metrics(recording: Recording, started_at: str | None) -> dict[str, Any]:
    if recording.channels == 1:
        spans = speech_segments(recording.tracks[0], recording.sample_rate)
        return {"voice_activity": [span.model_dump() for span in spans]}
    segments = {
        speaker: speech_segments(track, recording.sample_rate)
        for speaker, track in zip(SPEAKERS, recording.tracks, strict=True)
    }
    return audio_metrics(segments, recording.duration_ms) | {
        "evidence_timing": "audio",
        "speech_segments": {
            speaker: [span.model_dump() for span in spans] for speaker, spans in segments.items()
        },
        "recording_start": started_at,
    }


async def store_recording(
    ctx: dict[str, Any], workspace_id: str, id: str, sid: str, started_at: str | None = None
) -> None:
    settings: Settings = ctx["settings"]
    if settings.telephony_mode != "twilio":
        return
    sessions: async_sessionmaker[AsyncSession] = ctx["sessions"]
    try:
        async with sessions.begin() as session:
            call = await CallRepository(session, workspace_id).get(id, lock=True)
            if (
                call is None
                or call.recording_key is not None
                or call.purged_at is not None
                or call.status == m.CallStatus.VOICEMAIL
            ):
                return
        audio = await TwilioTelephony(settings).download_recording(sid)
        key = f"recordings/{workspace_id}/{id}.wav"
        metrics = await asyncio.to_thread(analyse_recording, audio, started_at)
        async with sessions.begin() as session:
            call = await CallRepository(session, workspace_id).get(id, lock=True)
            if (
                call is None
                or call.recording_key is not None
                or call.purged_at is not None
                or call.status == m.CallStatus.VOICEMAIL
            ):
                return
            await asyncio.to_thread(put_audio, settings, key, audio)
            call.recording_key = key
            if call.status in (m.CallStatus.DIALING, m.CallStatus.IN_CALL, m.CallStatus.JUDGING):
                timelines = WorkspaceScopedRepository(session, workspace_id, m.Timeline)
                rows = await timelines.page(None, 1, m.Timeline.call_id == id)
                if not rows:
                    await timelines.add(call_id=id, turns=[], truth_ledger=[], metrics=metrics)
    except Exception:
        if ctx["job_try"] < 3:
            raise Retry(defer=ctx["job_try"]) from None
        raise
