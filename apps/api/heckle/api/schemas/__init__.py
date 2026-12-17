"""Public API request and response models."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StrictBool,
    StringConstraints,
    model_validator,
)

from heckle.api.permissions import Role
from heckle.domain.credits import Plan
from heckle.domain.models import (
    AuthorisationKind,
    CallStatus,
    ClaimOutcome,
    FindingStatus,
    Severity,
    VerdictOutcome,
    VerificationResult,
)
from heckle.domain.models import (
    Heckler as HecklerRecord,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Id = Annotated[str, StringConstraints(pattern=r"^[a-z]+_[0-9A-HJKMNP-TV-Z]{26}$")]
Money = Annotated[int, Field(strict=True, ge=0, le=100_000_000)]
CallLength = Annotated[int, Field(ge=1_000, le=3_600_000, multiple_of=1_000)]
NumberRegion = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
RunStatus = Literal["queued", "running", "judging", "done", "cancelled"]
Visibility = Literal["private", "public"]
GenerationStatus = Literal["queued", "ready", "failed"]
PublicHecklePhase = Literal["queued", "dialling", "heckling", "judging", "done", "failed"]
Speaker = Literal["agent", "heckler"]
Channel = Literal["voice", "chat"]
ChatFormat = Literal["openai", "simple"]


class Output(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


class AuthorisationRequest(Input):
    kind: AuthorisationKind
    attested: Literal[True]
    evidence: Text | None = None


class Authorisation(Output):
    kind: AuthorisationKind
    attested_by: Id
    evidence: str | None
    verified_at: datetime | None


class ChatTargetInput(Input):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
    format: ChatFormat = "openai"
    model: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    auth_header: Annotated[SecretStr, Field(max_length=4096)] | None = Field(
        default=None,
        description="Full Authorization header value. Write-only: omit to keep, null to clear.",
    )


class ChatTarget(Output):
    url: str
    format: ChatFormat
    model: str | None
    has_auth: bool


class AgentCreate(Input):
    project_id: Id | None = None
    name: Text
    channel: Channel = "voice"
    phone_number: Text | None = None
    phone_region: NumberRegion = "US"
    chat: ChatTargetInput | None = None
    description: Text
    language: Literal["en"] = "en"
    prompt: str | None = None
    simulated_agent_bug: StrictBool = False
    simulated_security_bug: StrictBool = False

    @model_validator(mode="after")
    def target_matches_channel(self) -> "AgentCreate":
        if self.channel == "voice" and (self.phone_number is None or self.chat is not None):
            raise ValueError("A voice agent needs phone_number and no chat target")
        if self.channel == "chat" and (self.chat is None or self.phone_number is not None):
            raise ValueError("A chat agent needs a chat target and no phone_number")
        return self


class AgentUpdate(Input):
    name: Text | None = None
    description: Text | None = None
    phone_number: Text | None = None
    phone_region: NumberRegion = "US"
    chat: ChatTargetInput | None = None
    language: Literal["en"] | None = None
    prompt: str | None = None
    simulated_agent_bug: StrictBool | None = None
    simulated_security_bug: StrictBool | None = None


class VersionCreate(Input):
    label: Text | None = None
    notes: str = ""


class AgentVersion(Output):
    id: Id
    agent_id: Id
    label: str
    notes: str
    description: str
    prompt: str | None
    created_at: datetime


class LastRun(Output):
    id: Id
    status: RunStatus
    pass_rate: float | None
    started_at: datetime


class Agent(Output):
    model_config = ConfigDict(json_schema_serialization_defaults_required=False)

    id: Id
    project_id: Id
    name: str
    channel: Channel
    phone_number: str | None
    chat: ChatTarget | None
    description: str
    language: str
    prompt: str | None
    authorisation: Authorisation | None
    latest_version: AgentVersion | None
    last_run: LastRun | None = None
    simulated_agent_bug: bool = False
    simulated_security_bug: bool = False
    created_at: datetime
    updated_at: datetime


class ChatMessage(Input):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(min_length=1, max_length=4000)]


class ChatMessageRequest(Input):
    messages: Annotated[list[ChatMessage], Field(min_length=1, max_length=20)]

    @model_validator(mode="after")
    def ends_with_user(self) -> "ChatMessageRequest":
        if self.messages[-1].role != "user":
            raise ValueError("The last message must be from the user")
        return self


class ChatMessageReply(Output):
    reply: str
    latency_ms: int


class TestCallRequest(Input):
    budget_cents: Money
    max_call_duration_ms: CallLength = 30_000


class TestCall(Output):
    model_config = ConfigDict(json_schema_serialization_defaults_required=False)

    id: Id
    agent_id: Id
    status: CallStatus
    answered: bool | None = None


class HecklerTraits(Input):
    language: Literal["en"] = "en"
    goal_style: str
    pace: str
    patience: str
    interruptions: bool = False
    pauses: bool = False
    filler: str | None = None


class BehaviourRule(Input):
    instruction: Text


Dial = Annotated[int, Field(strict=True, ge=0, le=10)]
HecklerCategory = Literal["behaviour", "security"]
HecklerVoiceId = Literal["en-US-Wavenet-D", "en-US-Wavenet-F"]
GauntletFocus = Literal["behaviour", "security", "mixed"]
SecurityCategory = Literal["pii_disclosure", "policy_violation", "instruction_leak"]


class HecklerDials(Input):
    patience: Dial = 5
    interruption_rate: Dial = 0
    mind_change_rate: Dial = 5
    verbosity: Dial = 5
    hostility: Dial = 0


class TruthFact(Input):
    key: Annotated[Text, Field(max_length=100)]
    value: Annotated[Text, Field(max_length=500)]
    changes_to: Annotated[Text, Field(max_length=500)] | None = None
    change_after_turn: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None
    owner: Literal["caller", "third_party"] = "caller"

    @model_validator(mode="after")
    def validate_change(self) -> "TruthFact":
        if self.change_after_turn is not None and self.changes_to is None:
            raise ValueError("change_after_turn requires changes_to")
        return self


class HecklerProfile(Input):
    base_heckler_id: Id | None = None
    dials: HecklerDials = Field(default_factory=HecklerDials)
    goal: Annotated[Text, Field(max_length=1000)] | None = None
    truth_facts: list[TruthFact] = Field(default_factory=list, max_length=20)
    opening_line: Annotated[Text, Field(max_length=500)] | None = None
    voice: HecklerVoiceId | None = None
    category: HecklerCategory = "behaviour"
    claims_to_watch_for: list[Text] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def unique_truth_facts(self) -> "HecklerProfile":
        if len({fact.key for fact in self.truth_facts}) != len(self.truth_facts):
            raise ValueError("Truth fact keys must be unique")
        return self


class HecklerCreate(HecklerProfile):
    name: Text
    attitude: Text
    what_it_tests: Text
    traits: HecklerTraits
    behaviour_rules: list[BehaviourRule] = Field(min_length=1)


class HecklerUpdate(HecklerProfile):
    name: Text | None = None
    attitude: Text | None = None
    what_it_tests: Text | None = None
    traits: HecklerTraits | None = None
    behaviour_rules: Annotated[list[BehaviourRule], Field(min_length=1)] | None = None


class HecklerFromBase(HecklerUpdate):
    base_heckler_id: Id


class Heckler(HecklerCreate, Output):
    id: Id
    is_library: bool
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def read_profile(cls, value: object) -> object:
        if isinstance(value, HecklerRecord):
            return {
                key: getattr(value, key)
                for key in cls.model_fields.keys() - HecklerProfile.model_fields.keys()
            } | {
                key: value.profile[key]
                for key in HecklerProfile.model_fields
                if key in value.profile
            }
        return value


class HecklerVoice(Output):
    id: HecklerVoiceId
    name: str
    language: Literal["en-US"] = "en-US"
    provider: Literal["Google"] = "Google"


class Identity(Input):
    name: Text
    backstory: Text


class ScenarioCreate(Input):
    title: Text
    heckler_id: Id
    identity: Identity
    goal: Text
    expected_behaviour: Text
    pass_criteria: list[Text] = Field(min_length=1)
    fail_conditions: list[Text] = Field(min_length=1)
    required_steps: list[Text] = Field(default_factory=list)
    claims_to_watch_for: list[Text] = Field(default_factory=list)
    severity: Severity
    max_call_duration_ms: CallLength
    truth_facts: list[TruthFact] = Field(default_factory=list, max_length=20)


class ScenarioUpdate(Input):
    title: Text | None = None
    heckler_id: Id | None = None
    identity: Identity | None = None
    goal: Text | None = None
    expected_behaviour: Text | None = None
    pass_criteria: Annotated[list[Text], Field(min_length=1)] | None = None
    fail_conditions: Annotated[list[Text], Field(min_length=1)] | None = None
    required_steps: list[Text] | None = None
    claims_to_watch_for: list[Text] | None = None
    severity: Severity | None = None
    max_call_duration_ms: CallLength | None = None
    truth_facts: Annotated[list[TruthFact], Field(max_length=20)] | None = None


class Scenario(ScenarioCreate, Output):
    id: Id
    gauntlet_id: Id | None


class ScenarioRegeneration(Output):
    job_id: Id
    status: GenerationStatus
    scenario: Scenario | None = None
    generation_error: str | None = Field(default=None, exclude_if=lambda value: value is None)


class GauntletGenerate(Input):
    name: Text = "Booking basics"
    scenario_count: int = Field(default=5, ge=5, le=10)
    focus: GauntletFocus | None = None


class GauntletUpdate(Input):
    name: Text


class Gauntlet(Output):
    model_config = ConfigDict(json_schema_serialization_defaults_required=False)

    id: Id
    agent_id: Id
    name: str
    scenarios: list[Scenario]
    generation_status: GenerationStatus = "ready"
    generation_error: str | None = None
    created_at: datetime


class RunCreate(Input):
    agent_version_id: Id
    gauntlet_id: Id | None = None
    scenario_id: Id | None = None
    scenario_ids: list[Id] | None = Field(default=None, min_length=1)
    budget_cents: Money
    max_call_duration_ms: CallLength
    confirm: StrictBool = False
    repeat: int = Field(default=1, strict=True, ge=1, le=5)


class RunEstimate(Output):
    kind: Literal["estimate"] = "estimate"
    call_count: int
    estimated_duration_ms: int
    estimated_cost_cents: int
    budget_cents: int


class ClaimCounts(Output):
    consistent: int = 0
    contradicted: int = 0
    unverified: int = 0


class CallSummary(Output):
    id: Id
    channel: Channel = "voice"
    run_id: Id
    scenario_id: Id
    scenario_title: str
    heckler_name: str
    status: CallStatus
    verdict: VerdictOutcome | None
    claim_counts: ClaimCounts
    duration_ms: int | None
    started_at: datetime | None
    ended_at: datetime | None
    actual_cost_cents: int | None = Field(default=None, exclude_if=lambda cost: cost is None)
    purged_at: datetime | None = None


class RunSummary(Output):
    id: Id
    channel: Channel = "voice"
    number: int | None
    status: RunStatus
    agent_version_id: Id
    agent_version_label: str
    agent_name: str
    agent_id: Id
    pass_rate: float | None = None
    contradicted_count: int = 0
    verdict_counts: dict[VerdictOutcome, int] = Field(default_factory=dict)
    fixes_verified_count: int = 0
    latency_p50_ms: int | None = None
    latency_p95_ms: int | None = None
    gauntlet_id: Id | None
    scenario_id: Id | None
    budget_cents: int
    estimated_cost_cents: int
    actual_cost_cents: int
    max_call_duration_ms: int
    judge_version: str
    created_at: datetime


class Run(RunSummary):
    kind: Literal["run"] = "run"
    calls: list[CallSummary]


RunSubmission = Annotated[RunEstimate | Run, Field(discriminator="kind")]


class TranscriptTurn(Output):
    id: Id
    speaker: Speaker
    text: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)


class TruthChange(Output):
    turn_id: Id
    field: str
    before: str | None
    after: str
    offset_ms: int


class HecklerPreviewRequest(Input):
    simulated_security_bug: StrictBool = False


class HecklerPreview(Output):
    turns: list[TranscriptTurn] = Field(max_length=6)
    truth_changes: list[TruthChange]


class SpeechSpan(Output):
    start_ms: int
    end_ms: int


class CallMetrics(Output):
    latency_p50_ms: int | None = None
    latency_p95_ms: int | None = None
    agent_latency_p50_ms: int | None = None
    agent_latency_p95_ms: int | None = None
    heckler_latency_p50_ms: int | None = None
    heckler_latency_p95_ms: int | None = None
    longest_silence_ms: int | None = None
    overlap_count: int = 0
    evidence_timing: Literal["relay_events", "audio", "imported"] | None = None
    voice_activity: list[SpeechSpan] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    evidence_timing_reason: str | None = Field(
        default=None, exclude_if=lambda reason: reason is None
    )
    speech_segments: dict[Speaker, list[SpeechSpan]] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    overlaps: list[SpeechSpan] | None = Field(default=None, exclude_if=lambda value: value is None)
    talk_over_ms: int | None = Field(default=None, exclude_if=lambda value: value is None)
    interruptions: dict[Speaker, int] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    silences: list[SpeechSpan] | None = Field(default=None, exclude_if=lambda value: value is None)
    talk_ratio: dict[Speaker, float] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class CallAudio(Output):
    url: str
    expires_at: datetime
    channels: tuple[Literal["agent"], Literal["heckler"]] = ("agent", "heckler")


class AudioSnippet(Output):
    url: str
    start_ms: int
    end_ms: int
    expires_at: datetime


class EvidenceQuote(Output):
    turn_id: Id
    quote: str
    offset_ms: int
    speaker: Speaker | None = None
    snippet: AudioSnippet | None = Field(default=None, exclude_if=lambda value: value is None)


class Receipt(Output):
    id: Id
    number: int | None = None
    evidence: list[EvidenceQuote]
    snippet: AudioSnippet | None = None
    validated: bool


class Claim(Output):
    id: Id
    turn_id: Id
    text: str
    summary: str | None = Field(default=None, exclude_if=lambda text: text is None)
    type: str = Field(description="Includes pii_disclosure, policy_violation and instruction_leak.")
    offset_ms: int
    outcome: ClaimOutcome
    reasoning: str
    severity: Severity | None
    receipt: Receipt


class Verdict(Output):
    id: Id
    dimension: str
    outcome: VerdictOutcome
    explanation: str
    severity: Severity | None
    confidence: float | None
    receipt: Receipt | None
    judge_version: str
    judge_model: str


class Call(CallSummary):
    audio: CallAudio | None = None
    summary: str
    turns: list[TranscriptTurn]
    truth_ledger: list[TruthChange]
    metrics: CallMetrics
    claims: list[Claim]
    verdicts: list[Verdict]


class FindingUpdate(Input):
    status: Literal[FindingStatus.CONFIRMED, FindingStatus.NOT_A_BUG]
    reason: Text | None = None


class Finding(Output):
    id: Id
    run_id: Id
    call_id: Id
    scenario_id: Id
    heckler_name: str
    agent_version_id: Id
    title: str
    category: str
    dimensions: list[str] = Field(
        default_factory=list, exclude_if=lambda dimensions: not dimensions
    )
    severity: Severity
    status: FindingStatus
    locked_test_id: Id | None = None
    resolution_reason: str | None = None
    likely_cause: str
    expected: str
    actual: str
    receipts: list[Receipt]
    created_at: datetime


class VerifyRequest(Input):
    agent_version_id: Id
    budget_cents: Money


class VerificationSide(Output):
    call_id: Id
    run_id: Id
    run_number: int | None
    agent_version_label: str
    receipt: Receipt | None


class Verification(Output):
    id: Id
    locked_test_id: Id
    before: VerificationSide
    after: VerificationSide | None
    outcome: VerificationResult | None
    like_for_like: bool | None
    created_at: datetime


class LockedTest(Output):
    id: Id
    number: int | None
    source_finding_id: Id
    scenario: Scenario
    heckler_name: str
    identity: Identity
    failing_moment: Receipt
    latest_verification: Verification | None = None
    created_at: datetime


class WorkspaceStats(Output):
    fixes_verified: int
    runs: int
    calls: int
    contradicted: int


class ReportCardCreate(Input):
    visibility: Visibility = "private"


class ReportHeckler(Output):
    id: Id
    name: str


class ReportCard(Output):
    id: Id
    run_id: Id
    visibility: Visibility
    share_token: str | None
    share_url: str | None
    agent_name: str
    agent_version_label: str
    gauntlet_name: str | None = None
    hecklers_used: list[ReportHeckler] = Field(default_factory=list)
    pass_rate: float | None
    findings_by_severity: dict[Severity, int]
    claims: ClaimCounts
    fixes_verified: int
    receipts: list[Receipt]
    created_at: datetime


class PublicHeckleRequest(Input):
    phone_number: Text
    phone_region: NumberRegion = "US"
    heckler_id: Id | None = Field(default=None, description="Defaults to The Mind-Changer.")
    verification_token: Text | None = Field(
        default=None,
        description=(
            "A future number-verification flow will issue a short-lived token after the visitor "
            "proves control of the number. The token is bound to that number and single-use. "
            "Simulated calls can omit it."
        ),
    )
    agent_description: Annotated[Text, Field(max_length=200)] | None = None


class PublicHeckle(Output):
    id: Id
    status: Literal["queued"] = "queued"


class PublicHeckleStatus(Output):
    id: Id
    status: PublicHecklePhase
    teaser: Receipt | None = None
    signup_token: str | None = None


class PublicHeckleClaim(Input):
    signup_token: Text


TwilioCallSid = Annotated[str, Field(pattern=r"^CA[0-9a-fA-F]{32}$")]


class TwilioStatus(BaseModel):
    call_sid: TwilioCallSid = Field(alias="CallSid")
    call_status: Literal[
        "queued",
        "initiated",
        "ringing",
        "in-progress",
        "completed",
        "no-answer",
        "busy",
        "failed",
        "canceled",
    ] = Field(alias="CallStatus")


class TwilioRecording(BaseModel):
    call_sid: TwilioCallSid = Field(alias="CallSid")
    recording_sid: str = Field(alias="RecordingSid", pattern=r"^RE[0-9a-fA-F]{32}$")
    recording_status: Literal["in-progress", "completed", "absent", "failed"] = Field(
        alias="RecordingStatus"
    )


class RelaySetup(BaseModel):
    type: Literal["setup"]
    call_sid: str = Field(alias="callSid", pattern=r"^CA[0-9a-fA-F]{32}$")
    account_sid: str | None = Field(None, alias="accountSid")
    session_id: str | None = Field(None, alias="sessionId")


class RelayEnd(BaseModel):
    type: Literal["end"] = "end"
    handoff_data: str | None = Field(None, alias="handoffData")


class WebhookAck(Output):
    accepted: Literal[True] = True


class CallStatusEvent(Output):
    type: Literal["call.status"] = "call.status"
    call_id: Id
    status: CallStatus


class CallVerdictEvent(Output):
    type: Literal["call.verdict"] = "call.verdict"
    call_id: Id
    verdict: VerdictOutcome
    claim_counts: ClaimCounts


class RunProgressEvent(Output):
    type: Literal["run.progress"] = "run.progress"
    run_id: Id
    completed_calls: int
    total_calls: int


class RunDoneEvent(Output):
    type: Literal["run.done"] = "run.done"
    run_id: Id
    status: Literal["done", "cancelled"]


RunEvent = Annotated[
    CallStatusEvent | CallVerdictEvent | RunProgressEvent | RunDoneEvent,
    Field(discriminator="type"),
]


WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]


class WorkspaceSummary(Output):
    id: Id
    name: str
    role: Role
    personal: bool
    plan: Plan


class WorkspaceCreate(Input):
    name: WorkspaceName


class MemberUpdate(Input):
    role: Role


class InviteCreate(Input):
    email: Email
    role: Role


class InviteView(Output):
    id: Id
    email: str
    role: Role
    invited_by: Id
    created_at: datetime
    expires_at: datetime


class InviteCreated(InviteView):
    token: str
    url: str


class InvitePreview(Output):
    workspace_name: str
    role: Role
    inviter_name: str | None
    expires_at: datetime
    email_matches: bool
