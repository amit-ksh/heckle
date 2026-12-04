"""Purge expired evidence while retaining aggregate results and active locked receipts."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.api.auth import workspace_entitlements
from heckle.api.call_data import call_view, mask_disclosure, verification_receipt
from heckle.api.report_data import report_evidence
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, WorkspaceScopedRepository
from heckle.llm import LLMClient
from heckle.storage import delete_audio
from heckle.workers.status import TERMINAL, set_status


def snippet_keys(receipt: dict[str, Any]) -> set[str]:
    return {
        snippet["key"]
        for snippet in [receipt.get("snippet"), *receipt.get("snippets", {}).values()]
        if isinstance(snippet, dict) and isinstance(snippet.get("key"), str)
    }


async def purge_call(
    session: AsyncSession, call: m.Call, settings: Settings, llm: LLMClient | None, now: datetime
) -> dict[str, int]:
    workspace_id = call.workspace_id
    findings = await WorkspaceScopedRepository(session, workspace_id, m.Finding).list(
        m.Finding.call_id == call.id
    )
    locks = await WorkspaceScopedRepository(session, workspace_id, m.LockedTest).list(
        m.LockedTest.source_finding_id.in_([finding.id for finding in findings]),
        m.LockedTest.deleted_at.is_(None),
    )
    locked_receipts = {lock.failing_moment.get("id") for lock in locks}
    locked_turns = {
        item["turn_id"] for lock in locks for item in lock.failing_moment.get("evidence", [])
    }
    timelines = await WorkspaceScopedRepository(session, workspace_id, m.Timeline).list(
        m.Timeline.call_id == call.id
    )
    timeline = timelines[0] if timelines else None
    first_purge = call.purged_at is None
    claims = await WorkspaceScopedRepository(session, workspace_id, m.Claim).list(
        m.Claim.call_id == call.id
    )
    verdicts = await WorkspaceScopedRepository(session, workspace_id, m.Verdict).list(
        m.Verdict.call_id == call.id
    )
    evidence: list[m.Claim | m.Verdict] = [*claims, *verdicts]
    by_receipt = [
        (row.receipt.get("id") or f"rcp_{row.id.split('_', 1)[-1]}", row) for row in evidence
    ]
    active_replay = await session.scalar(
        select(m.Verification.id)
        .join(m.LockedTest, m.LockedTest.id == m.Verification.locked_test_id)
        .where(
            m.Verification.workspace_id == workspace_id,
            m.Verification.after_call_id == call.id,
            m.LockedTest.workspace_id == workspace_id,
            m.LockedTest.deleted_at.is_(None),
        )
        .limit(1)
    )
    view = await call_view(session, call, admin=True) if first_purge or active_replay else None
    if active_replay and view is not None and (receipt := verification_receipt(view)):
        locked_receipts.add(receipt.id)
        locked_turns.update(item.turn_id for item in receipt.evidence)
    if not first_purge and (
        (timeline is None or all(turn["id"] in locked_turns for turn in timeline.turns))
        and all(id in locked_receipts or not row.receipt.get("evidence") for id, row in by_receipt)
    ):
        return {}

    if view is None:
        view = await call_view(session, call, admin=True)
    if first_purge:
        safe = view.model_copy(deep=True)
        mask_disclosure(call, safe)
        archived = await report_evidence(call, safe, settings, redact=True, llm=llm)
        call.archived_receipts = {
            id: receipt.model_dump(mode="json") for id, receipt in archived.items()
        }
    outcomes: dict[str, m.ClaimOutcome | m.VerdictOutcome] = {
        claim.id: claim.outcome for claim in view.claims
    }
    outcomes.update({verdict.id: verdict.outcome for verdict in view.verdicts})
    validated = {
        verdict.id for verdict in view.verdicts if verdict.receipt and verdict.receipt.validated
    }
    remove = {call.recording_key} if call.recording_key else set()
    keep: set[str] = set()
    for id, row in by_receipt:
        model = type(row)
        raw = row.receipt
        locked = id in locked_receipts
        (keep if locked else remove).update(snippet_keys(raw))

        # Retention is the only writer allowed to erase append-only evidence.
        fields: dict[str, Any] = {"receipt": raw if locked else {}}
        if first_purge:
            if isinstance(row, m.Claim):
                fields.update(
                    text="", summary=None, reasoning="", outcome=outcomes.get(row.id, row.outcome)
                )
            else:
                fields.update(explanation="", validated=row.id in validated)
                fields["outcome"] = outcomes.get(row.id, m.VerdictOutcome.INCONCLUSIVE)
        if isinstance(row, m.Verdict) and not locked and fields.get("validated", row.validated):
            # The receipt was verified before its source transcript was destroyed.
            fields["receipt"] = {"purged": True}
        await session.execute(
            update(model)
            .where(model.workspace_id == workspace_id, model.call_id == call.id, model.id == row.id)
            .values(**fields)
        )
    for key in remove - keep:
        await asyncio.to_thread(delete_audio, settings, key)
    count = {
        "purged_calls": int(first_purge),
        "deleted_audio": len(remove - keep),
        "cleared_turns": 0,
        "deleted_events": 0,
    }
    if timeline is not None:
        turns = [turn for turn in timeline.turns if turn["id"] in locked_turns]
        count["cleared_turns"] = len(timeline.turns) - len(turns)
        timeline.turns = turns
        timeline.truth_ledger = []
        if first_purge:
            timeline.metrics = view.metrics.model_dump(
                mode="json", exclude={"speech_segments", "voice_activity", "overlaps", "silences"}
            )
    if first_purge:
        removed = await session.execute(
            delete(m.CallEvent)
            .where(m.CallEvent.workspace_id == workspace_id, m.CallEvent.call_id == call.id)
            .returning(m.CallEvent.id)
        )
        count["deleted_events"] = len(removed.all())
        for finding in findings:
            finding.likely_cause = ""
            finding.resolution_reason = None
        call.recording_key = None
        call.redaction_map = None
        call.purged_at = now
    return count


async def purge_retention(ctx: dict[str, Any]) -> None:
    sessions: async_sessionmaker[AsyncSession] = ctx["sessions"]
    settings: Settings = ctx["settings"]
    now = datetime.now(UTC)
    async with sessions() as session:
        workspace_ids = list(await session.scalars(select(m.Workspace.id)))
    for workspace_id in workspace_ids:
        async with sessions.begin() as session:
            workspace = await session.get(m.Workspace, workspace_id, with_for_update=True)
            if workspace is None:
                continue
            plan, _ = workspace_entitlements(workspace, settings)
            cutoff = now - timedelta(
                days=settings.retention_days(plan, workspace.retention_days_override)
            )
            repo = CallRepository(session, workspace_id)
            retained = select(m.Timeline.call_id).where(
                m.Timeline.workspace_id == workspace_id,
                func.jsonb_array_length(m.Timeline.turns) > 0,
            )
            counts = {
                "purged_calls": 0,
                "deleted_audio": 0,
                "cleared_turns": 0,
                "deleted_events": 0,
            }
            cursor = None
            while batch := await repo.page(
                cursor,
                100,
                (
                    (
                        m.Call.purged_at.is_(None)
                        & (func.coalesce(m.Call.ended_at, m.Call.created_at) < cutoff)
                    )
                    | (m.Call.purged_at.is_not(None) & m.Call.id.in_(retained))
                ),
            ):
                for row in batch:
                    call = await repo.get(row.id, lock=True)
                    if call is None or (
                        call.purged_at is None and (call.ended_at or call.created_at) >= cutoff
                    ):
                        continue
                    if call.status not in TERMINAL:
                        await set_status(
                            session,
                            ctx["redis"],
                            call,
                            m.CallStatus.INTERRUPTED_BY_INFRA,
                            settings=settings,
                        )
                    for key, count in (
                        await purge_call(session, call, settings, ctx.get("llm"), now)
                    ).items():
                        counts[key] += count
                cursor = batch[-1].id
            await WorkspaceScopedRepository(session, workspace_id, m.AuditLog).add(
                actor="system", action="retention.purge", target=workspace_id, details=counts
            )
