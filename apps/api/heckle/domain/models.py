"""Typed PostgreSQL models for Heckle's workspaces and call evidence."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from heckle.core.ids import new_id

LIBRARY_WORKSPACE_ID = "wsp_00000000000000000000000000"
PUBLIC_WORKSPACE_ID = "wsp_00000000000000000000000001"


class CallStatus(StrEnum):
    QUEUED = "queued"
    DIALING = "dialing"
    IN_CALL = "in_call"
    JUDGING = "judging"
    DONE = "done"
    NO_ANSWER = "no_answer"
    VOICEMAIL = "voicemail"
    COULDNT_CONNECT = "couldnt_connect"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    INTERRUPTED_BY_INFRA = "interrupted_by_infra"


class VerdictOutcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    INCONCLUSIVE = "inconclusive"


class ClaimOutcome(StrEnum):
    CONSISTENT = "consistent"
    CONTRADICTED = "contradicted"
    UNVERIFIED = "unverified"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class FindingStatus(StrEnum):
    OPEN = "open"
    CONFIRMED = "confirmed"
    NOT_A_BUG = "not_a_bug"
    LOCKED = "locked"


class VerificationResult(StrEnum):
    FIX_VERIFIED = "fix_verified"
    STILL_FAILING = "still_failing"
    NEW_FAILURE = "new_failure"
    CONNECTION_FAILED = "connection_failed"


class AuthorisationKind(StrEnum):
    OWNED = "owned"
    PERMISSION = "permission"


def enum_type(enum: type[StrEnum], name: str) -> Enum:
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
    )


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s_%(column_1_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        Decimal: Numeric(18, 8),
        dict[str, Any]: JSONB,
        list[dict[str, Any]]: JSONB,
        AuthorisationKind: enum_type(AuthorisationKind, "authorisation_kind"),
        CallStatus: enum_type(CallStatus, "call_status"),
        ClaimOutcome: enum_type(ClaimOutcome, "claim_outcome"),
        FindingStatus: enum_type(FindingStatus, "finding_status"),
        Severity: enum_type(Severity, "severity"),
        VerificationResult: enum_type(VerificationResult, "verification_result"),
        VerdictOutcome: enum_type(VerdictOutcome, "verdict_outcome"),
    }


def entity_id(prefix: str) -> Mapped[str]:
    return mapped_column(String(40), primary_key=True, default=lambda: new_id(prefix))


def workspace_fk(column: str, table: str, *, scope: str = "workspace_id") -> ForeignKeyConstraint:
    return ForeignKeyConstraint([column, scope], [f"{table}.id", f"{table}.workspace_id"])


class CreatedRecord:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UpdatedRecord:
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class WorkspaceRecord(CreatedRecord, Base):
    __abstract__ = True

    id: Mapped[str]
    workspace_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )


class Workspace(CreatedRecord, UpdatedRecord, Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = entity_id("wsp")
    name: Mapped[str]
    plan: Mapped[str] = mapped_column(server_default="free")
    limits: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    # "personal:<user id>" for personal workspaces; NULL for team workspaces made in the API.
    scope_key: Mapped[str | None] = mapped_column(unique=True)
    personal: Mapped[bool] = mapped_column(server_default=text("false"))
    billing_features: Mapped[list[str] | None] = mapped_column(JSONB)
    billing_observed_at: Mapped[int | None] = mapped_column(BigInteger)
    billing_expires_at: Mapped[datetime | None]
    billing_source: Mapped[str | None]
    redact_report_cards: Mapped[bool] = mapped_column(server_default=text("true"))
    retention_days_override: Mapped[int | None]


class Member(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "members"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id"),
        UniqueConstraint("id", "workspace_id"),
    )

    id: Mapped[str] = entity_id("mem")
    user_id: Mapped[str]
    role: Mapped[str]
    name: Mapped[str | None]
    email: Mapped[str | None]
    removed: Mapped[bool] = mapped_column(server_default=text("false"))


class WorkspaceInvite(WorkspaceRecord):
    __tablename__ = "workspace_invites"
    __table_args__ = (
        workspace_fk("invited_by", "members"),
        workspace_fk("accepted_by", "members"),
        Index("ix_workspace_invites_workspace_email", "workspace_id", "email"),
    )

    id: Mapped[str] = entity_id("inv")
    email: Mapped[str]
    role: Mapped[str]
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    accepted_by: Mapped[str | None] = mapped_column(String(40))
    revoked_at: Mapped[datetime | None]


class Project(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("id", "workspace_id"),)

    id: Mapped[str] = entity_id("prj")
    name: Mapped[str]


class Agent(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "agents"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        workspace_fk("project_id", "projects"),
        CheckConstraint("phone_number ~ '^\\+[1-9][0-9]{1,14}$'", name="phone_e164"),
        CheckConstraint(
            "(channel = 'voice' AND phone_number IS NOT NULL AND chat_url IS NULL)"
            " OR (channel = 'chat' AND phone_number IS NULL AND chat_url IS NOT NULL)",
            name="channel_target",
        ),
    )

    id: Mapped[str] = entity_id("agt")
    project_id: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(server_default="Agent")
    prompt: Mapped[str | None]
    channel: Mapped[str] = mapped_column(server_default="voice")
    phone_number: Mapped[str | None] = mapped_column(String(16))
    chat_url: Mapped[str | None]
    chat_format: Mapped[str | None]
    chat_model: Mapped[str | None]
    chat_auth_encrypted: Mapped[str | None]
    description: Mapped[str]
    language: Mapped[str] = mapped_column(server_default="en")
    simulated_agent_bug: Mapped[bool] = mapped_column(server_default=text("false"))
    simulated_security_bug: Mapped[bool] = mapped_column(server_default=text("false"))
    deleted_at: Mapped[datetime | None]
    authorisation_kind: Mapped[AuthorisationKind | None]
    authorisation_attested_by: Mapped[str | None]
    authorisation_evidence: Mapped[dict[str, Any] | None]
    authorisation_verified_at: Mapped[datetime | None]


class AgentVersion(WorkspaceRecord):
    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("id", "workspace_id"), workspace_fk("agent_id", "agents"))

    id: Mapped[str] = entity_id("av")
    agent_id: Mapped[str] = mapped_column(String(40))
    label: Mapped[str]
    notes: Mapped[str] = mapped_column(server_default="")
    description: Mapped[str]
    prompt: Mapped[str | None]


class Heckler(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "hecklers"
    __table_args__ = (UniqueConstraint("id", "workspace_id"),)

    id: Mapped[str] = entity_id("hkl")
    name: Mapped[str]
    attitude: Mapped[str]
    traits: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    behaviour_rules: Mapped[list[dict[str, Any]]] = mapped_column(
        server_default=text("'[]'::jsonb")
    )
    what_it_tests: Mapped[str]
    profile: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    deleted_at: Mapped[datetime | None]

    @property
    def is_library(self) -> bool:
        return self.workspace_id == LIBRARY_WORKSPACE_ID


class Gauntlet(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "gauntlets"
    __table_args__ = (UniqueConstraint("id", "workspace_id"), workspace_fk("agent_id", "agents"))

    id: Mapped[str] = entity_id("gnt")
    agent_id: Mapped[str] = mapped_column(String(40))
    name: Mapped[str]

    generation_status: Mapped[str] = mapped_column(server_default="ready")
    generation_error: Mapped[str | None]


class Scenario(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "scenarios"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        workspace_fk("gauntlet_id", "gauntlets"),
        workspace_fk("heckler_id", "hecklers", scope="heckler_workspace_id"),
        CheckConstraint(
            f"heckler_workspace_id IN (workspace_id, '{LIBRARY_WORKSPACE_ID}')",
            name="heckler_scope",
        ),
        CheckConstraint("max_length_seconds > 0", name="positive_max_length"),
    )

    id: Mapped[str] = entity_id("scn")
    gauntlet_id: Mapped[str | None] = mapped_column(String(40))
    heckler_id: Mapped[str] = mapped_column(String(40))
    heckler_workspace_id: Mapped[str] = mapped_column(String(40))
    # Identity, goal, expected behaviour, pass/fail criteria, required steps, and claims to watch.
    details: Mapped[dict[str, Any]]
    severity: Mapped[Severity]
    max_length_seconds: Mapped[int]


class Run(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        UniqueConstraint("workspace_id", "number"),
        workspace_fk("agent_version_id", "agent_versions"),
        workspace_fk("gauntlet_id", "gauntlets"),
        workspace_fk("scenario_id", "scenarios"),
        CheckConstraint("num_nonnulls(gauntlet_id, scenario_id) = 1", name="one_target"),
        CheckConstraint("budget >= 0 AND estimated_cost >= 0 AND actual_cost >= 0", name="costs"),
        CheckConstraint("max_call_seconds > 0", name="positive_max_call_seconds"),
    )

    id: Mapped[str] = entity_id("run")
    number: Mapped[int]
    agent_version_id: Mapped[str] = mapped_column(String(40))
    gauntlet_id: Mapped[str | None] = mapped_column(String(40))
    scenario_id: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(server_default="queued")
    budget: Mapped[Decimal]
    estimated_cost: Mapped[Decimal]
    actual_cost: Mapped[Decimal] = mapped_column(server_default="0")
    judge_version: Mapped[str]
    max_call_seconds: Mapped[int]


class Call(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "calls"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        workspace_fk("run_id", "runs"),
        workspace_fk("scenario_id", "scenarios"),
    )

    id: Mapped[str] = entity_id("call")
    run_id: Mapped[str] = mapped_column(String(40))
    scenario_id: Mapped[str] = mapped_column(String(40))
    scenario_snapshot: Mapped[dict[str, Any]]
    twilio_call_sid: Mapped[str | None] = mapped_column(unique=True)
    status: Mapped[CallStatus] = mapped_column(server_default=CallStatus.QUEUED)
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    recording_key: Mapped[str | None]
    provider_duration_seconds: Mapped[int | None]
    recording_duration_seconds: Mapped[int | None]
    actual_cost: Mapped[Decimal] = mapped_column(server_default="0")
    reserved_cost: Mapped[Decimal] = mapped_column(server_default="0")
    imported: Mapped[bool] = mapped_column(server_default=text("false"))
    purged_at: Mapped[datetime | None]
    redaction_map: Mapped[list[dict[str, Any]] | None]
    archived_receipts: Mapped[dict[str, Any] | None]


class CallEvent(WorkspaceRecord):
    __tablename__ = "call_events"
    __table_args__ = (
        workspace_fk("call_id", "calls"),
        Index("ix_call_events_call_id_seq", "call_id", "seq"),
        {"postgresql_partition_by": "RANGE (created_at)"},
    )

    id: Mapped[str] = entity_id("evt")
    # PostgreSQL requires the partition key to be part of the primary key.
    created_at: Mapped[datetime] = mapped_column(primary_key=True, server_default=func.now())
    call_id: Mapped[str] = mapped_column(String(40))
    seq: Mapped[int] = mapped_column(BigInteger)
    type: Mapped[str]
    offset_ms: Mapped[int]
    payload: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class Timeline(WorkspaceRecord):
    __tablename__ = "timelines"
    __table_args__ = (workspace_fk("call_id", "calls"),)

    id: Mapped[str] = entity_id("tln")
    call_id: Mapped[str] = mapped_column(String(40), unique=True)
    turns: Mapped[list[dict[str, Any]]]
    metrics: Mapped[dict[str, Any]]
    truth_ledger: Mapped[list[dict[str, Any]]]


class Claim(WorkspaceRecord):
    __tablename__ = "claims"
    __table_args__ = (UniqueConstraint("id", "workspace_id"), workspace_fk("call_id", "calls"))

    id: Mapped[str] = entity_id("clm")
    call_id: Mapped[str] = mapped_column(String(40))
    turn_id: Mapped[str]
    text: Mapped[str]
    summary: Mapped[str | None]
    type: Mapped[str]
    outcome: Mapped[ClaimOutcome]
    reasoning: Mapped[str]
    receipt: Mapped[dict[str, Any]]


class Verdict(WorkspaceRecord):
    __tablename__ = "verdicts"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        workspace_fk("call_id", "calls"),
        CheckConstraint(
            "jsonb_typeof(receipt) = 'object' AND "
            "(outcome = 'inconclusive' OR (validated AND receipt <> '{}'::jsonb))",
            name="validated_receipt",
        ),
    )

    id: Mapped[str] = entity_id("vdt")
    call_id: Mapped[str] = mapped_column(String(40))
    dimension: Mapped[str]
    outcome: Mapped[VerdictOutcome]
    explanation: Mapped[str]
    severity: Mapped[Severity | None]
    confidence: Mapped[float | None]
    receipt: Mapped[dict[str, Any]]
    validated: Mapped[bool] = mapped_column(server_default=text("false"))
    judge_version: Mapped[str]
    judge_model: Mapped[str]


class Finding(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        workspace_fk("call_id", "calls"),
        workspace_fk("verdict_id", "verdicts"),
        workspace_fk("claim_id", "claims"),
    )

    id: Mapped[str] = entity_id("fnd")
    call_id: Mapped[str] = mapped_column(String(40))
    verdict_id: Mapped[str | None] = mapped_column(String(40))
    claim_id: Mapped[str | None] = mapped_column(String(40))
    category: Mapped[str]
    dimensions: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    severity: Mapped[Severity]
    status: Mapped[FindingStatus] = mapped_column(server_default=FindingStatus.OPEN)
    likely_cause: Mapped[str]
    resolution_reason: Mapped[str | None]


class LockedTest(WorkspaceRecord):
    __tablename__ = "locked_tests"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id"),
        workspace_fk("source_finding_id", "findings"),
    )

    id: Mapped[str] = entity_id("lkt")
    source_finding_id: Mapped[str] = mapped_column(String(40))
    frozen_scenario: Mapped[dict[str, Any]]
    frozen_heckler: Mapped[dict[str, Any]]
    frozen_identity: Mapped[dict[str, Any]]
    failing_moment: Mapped[dict[str, Any]]
    deleted_at: Mapped[datetime | None]


class Verification(WorkspaceRecord):
    __tablename__ = "verifications"
    __table_args__ = (
        workspace_fk("locked_test_id", "locked_tests"),
        workspace_fk("before_call_id", "calls"),
        workspace_fk("after_call_id", "calls"),
    )

    id: Mapped[str] = entity_id("ver")
    locked_test_id: Mapped[str] = mapped_column(String(40))
    before_call_id: Mapped[str] = mapped_column(String(40))
    after_call_id: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[VerificationResult | None]


class ReportCard(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "report_cards"
    __table_args__ = (workspace_fk("run_id", "runs"),)

    id: Mapped[str] = entity_id("rpt")
    run_id: Mapped[str] = mapped_column(String(40))
    share_token: Mapped[str] = mapped_column(unique=True)
    visibility: Mapped[str] = mapped_column(server_default="private")
    branding: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    claimed_workspace_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("workspaces.id", ondelete="CASCADE")
    )


class CostLedger(WorkspaceRecord):
    __tablename__ = "cost_ledger"
    __table_args__ = (workspace_fk("call_id", "calls"),)

    id: Mapped[str] = entity_id("cst")
    call_id: Mapped[str | None] = mapped_column(String(40))
    twilio_minutes: Mapped[Decimal]
    twilio_cost: Mapped[Decimal]
    llm_tokens: Mapped[int] = mapped_column(BigInteger)
    llm_cost: Mapped[Decimal]
    breakdown: Mapped[dict[str, Any]]


class CreditGrant(Base):
    __tablename__ = "credits"
    __table_args__ = (CheckConstraint("amount > 0 AND reset_at > starts_at", name="valid_grant"),)

    workspace_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    plan: Mapped[str] = mapped_column(primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(primary_key=True)
    amount: Mapped[int]
    reset_at: Mapped[datetime]
    event_at: Mapped[int] = mapped_column(BigInteger)
    low_alerted_at: Mapped[datetime | None]


class ApiKey(WorkspaceRecord):
    __tablename__ = "api_keys"
    __table_args__ = (workspace_fk("created_by", "members"),)

    id: Mapped[str] = entity_id("key")
    name: Mapped[str]
    prefix: Mapped[str] = mapped_column(String(8))
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[str] = mapped_column(String(40))
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class CiCheck(WorkspaceRecord):
    __tablename__ = "ci_checks"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key"),
        UniqueConstraint("workspace_id", "run_id"),
        workspace_fk("agent_id", "agents"),
        workspace_fk("run_id", "runs"),
    )

    id: Mapped[str] = entity_id("ci")
    agent_id: Mapped[str] = mapped_column(String(40))
    run_id: Mapped[str | None] = mapped_column(String(40))
    idempotency_key: Mapped[str | None] = mapped_column(String(255))
    commit_sha: Mapped[str | None]
    ref: Mapped[str | None]
    repo: Mapped[str | None]
    pr_number: Mapped[int | None]
    refusal: Mapped[dict[str, Any] | None]


class AlertChannel(WorkspaceRecord, UpdatedRecord):
    __tablename__ = "alert_channels"

    id: Mapped[str] = entity_id("ach")
    kind: Mapped[str]
    name: Mapped[str]
    target_url: Mapped[str]
    events: Mapped[list[str]] = mapped_column(JSONB)
    enabled: Mapped[bool]
    signing_secret: Mapped[str | None]


class AlertDelivery(WorkspaceRecord):
    __tablename__ = "alert_deliveries"
    __table_args__ = (
        UniqueConstraint("workspace_id", "channel_id", "event", "event_key", "attempt"),
    )

    id: Mapped[str] = entity_id("adl")
    channel_id: Mapped[str] = mapped_column(String(40))
    event: Mapped[str]
    event_key: Mapped[str]
    payload: Mapped[dict[str, Any] | None]
    status: Mapped[str]
    response_code: Mapped[int | None]
    error: Mapped[str | None]
    attempt: Mapped[int]


class AuditLog(WorkspaceRecord):
    __tablename__ = "audit_log"

    id: Mapped[str] = entity_id("aud")
    actor: Mapped[str]
    action: Mapped[str]
    target: Mapped[str]
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
