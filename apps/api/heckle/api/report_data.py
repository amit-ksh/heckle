"""Validate report evidence before projecting it into a shareable form."""

import structlog

from heckle.api import schemas as s
from heckle.api.call_data import disclosure_in, redact_receipt, truth_values
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.evidence.pii import redactions, regex_values, replace_values
from heckle.llm import LLMClient, create_llm_client

log = structlog.get_logger(__name__)


async def report_evidence(
    row: m.Call,
    call: s.Call,
    settings: Settings | None,
    *,
    redact: bool,
    llm: LLMClient | None = None,
) -> dict[str, s.Receipt]:
    if row.purged_at is not None:
        return {
            id: s.Receipt.model_validate(receipt)
            for id, receipt in (row.archived_receipts or {}).items()
        }
    items: list[s.Claim | s.Verdict] = [*call.claims, *call.verdicts]
    receipts = {
        item.id: receipt.model_copy(deep=True)
        for item in items
        if (receipt := item.receipt) and receipt.validated
    }
    if redact and receipts:
        texts = [turn.text for turn in call.turns] + [
            quote.quote for receipt in receipts.values() for quote in receipt.evidence
        ]
        if settings is not None and settings.pii_redaction == "llm":
            try:
                values = await redactions(texts, llm or create_llm_client(settings))
            except Exception as exc:
                log.warning("report_redaction_failed", error_type=type(exc).__name__)
                values = regex_values(texts)
        else:
            values = regex_values(texts)
        values.update({value: "[REDACTED]" for value in truth_values(row)})
        sanitized_turns = {
            turn.id: sanitized
            for turn in call.turns
            if (sanitized := replace_values(turn.text, values)) != turn.text
        }
        if (
            row.imported
            or disclosure_in(call)
            or sanitized_turns
            or any(
                replace_values(quote.quote, values) != quote.quote
                for receipt in receipts.values()
                for quote in receipt.evidence
            )
        ):
            for receipt in receipts.values():
                redact_receipt(receipt, values)
                for quote in receipt.evidence:
                    if (
                        quote.turn_id in sanitized_turns
                        and quote.quote.casefold() not in sanitized_turns[quote.turn_id].casefold()
                    ):
                        quote.quote = "[REDACTED]"
    elif row.imported:
        for receipt in receipts.values():
            redact_receipt(receipt, {})
    return receipts
