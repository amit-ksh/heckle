"""Store completed dual-channel Twilio recordings in the private bucket."""

import asyncio
from typing import Any

from arq import Retry
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.core.config import Settings
from heckle.domain.repo import CallRepository
from heckle.storage import recording_client
from heckle.telephony.provider import TwilioTelephony


async def store_recording(ctx: dict[str, Any], workspace_id: str, id: str, sid: str) -> None:
    settings: Settings = ctx["settings"]
    if settings.telephony_mode != "twilio":
        return
    storage = recording_client(settings)
    if storage is None:
        return
    sessions: async_sessionmaker[AsyncSession] = ctx["sessions"]
    try:
        async with sessions.begin() as session:
            call = await CallRepository(session, workspace_id).get(id, lock=True)
            if call is None or call.recording_key is not None:
                return
        audio = await TwilioTelephony(settings).download_recording(sid)
        key = f"recordings/{workspace_id}/{id}.wav"
        await asyncio.to_thread(
            storage.put_object,
            Bucket=settings.r2_bucket,
            Key=key,
            Body=audio,
            ContentType="audio/wav",
        )
        async with sessions.begin() as session:
            await CallRepository(session, workspace_id).update(id, recording_key=key)
    except Exception:
        if ctx["job_try"] < 3:
            raise Retry(defer=ctx["job_try"]) from None
        raise
