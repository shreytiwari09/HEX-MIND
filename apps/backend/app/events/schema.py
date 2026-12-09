"""Event schema v1 (plan §4.1): one payload model per event type.

This is the backend/frontend contract for the live event stream. `append_event` validates every
payload against it, and `export_schema` generates the JSON Schema the renderer's TypeScript
types are built from.

Versions: v1 froze at the end of M3. v2 (P1) adds the monitoring events fed by ADK and CrewAI
callbacks through the TelemetryHub (agent_started, agent_finished, callback_fired,
schema_validated) and reserves guardrail_triggered, a2a_message and prompt_variant_selected for
P2/P4. v3 (P2) gives a2a_message the fields both ends of an A2A exchange record. v4 (P3) adds
the mission events (mission, milestone and feature status, handoffs, checkpoints, Needs you)
that the Mission Control stream carries. v5 (P4) adds key_rotated, a pool key swapped after a
rate limit, quota or auth error. v6 (P4) adds budget_warning and escalated. v7 (P5) adds
validator_started and validator_reported. v8 (P7) adds the request and response hashes to
llm_call_completed (the audit trail). v9 (D88) adds the "langgraph" framework: Google ADK was
replaced by LangGraph; "adk" stays valid for events recorded before. v10 (D94) adds
attempt_rejected, why an attempt at a feature was turned down. Any change needs agreement
from all owners and bumps SCHEMA_VERSION.

Payloads carry `stub: true` when the work they describe was not really performed (M2 worker
stubs). The UI must label such events instead of presenting them as agent progress.
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict

SCHEMA_VERSION = 10

Complexity = Literal["low", "medium", "high"]
# "adk" and "crewai" are no longer written (D88, D89); runs recorded before stay readable.
Framework = Literal["adk", "langgraph", "crewai"]


class EventType(StrEnum):
    RUN_CREATED = "run_created"
    RUN_STATUS_CHANGED = "run_status_changed"
    ROUTER_DECIDED = "router_decided"
    TASK_CREATED = "task_created"
    TASK_CLAIMED = "task_claimed"
    TASK_STARTED = "task_started"
    TOOL_CALLED = "tool_called"
    LLM_CALL_STARTED = "llm_call_started"
    LLM_CALL_COMPLETED = "llm_call_completed"
    PROVIDER_FALLBACK = "provider_fallback"
    CHECK_STARTED = "check_started"
    CHECK_COMPLETED = "check_completed"
    REVIEW_STARTED = "review_started"
    REVIEW_COMPLETED = "review_completed"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"
    TASK_BLOCKED = "task_blocked"
    DIFF_READY = "diff_ready"
    RUN_COMPLETED = "run_completed"
    RUN_FAILED = "run_failed"
    RUN_CANCELLED = "run_cancelled"
    # v2: monitoring via callbacks (TelemetryHub)
    AGENT_STARTED = "agent_started"
    AGENT_FINISHED = "agent_finished"
    CALLBACK_FIRED = "callback_fired"
    SCHEMA_VALIDATED = "schema_validated"
    GUARDRAIL_TRIGGERED = "guardrail_triggered"
    A2A_MESSAGE = "a2a_message"
    PROMPT_VARIANT_SELECTED = "prompt_variant_selected"
    # v4: missions (P3). The mission's run owns the event log, so these share its `seq`.
    MISSION_STATUS_CHANGED = "mission_status_changed"
    MILESTONE_STATUS_CHANGED = "milestone_status_changed"
    FEATURE_STATUS_CHANGED = "feature_status_changed"
    HANDOFF_RECORDED = "handoff_recorded"
    CHECKPOINT_CREATED = "checkpoint_created"
    NEED_RAISED = "need_raised"
    NEED_ANSWERED = "need_answered"
    # v5: model routing (P4)
    KEY_ROTATED = "key_rotated"
    BUDGET_WARNING = "budget_warning"
    ESCALATED = "escalated"
    # v7: validators (P5)
    VALIDATOR_STARTED = "validator_started"
    VALIDATOR_REPORTED = "validator_reported"
    # v10: why an attempt at a feature was rejected (D94)
    ATTEMPT_REJECTED = "attempt_rejected"


class Payload(BaseModel):
    # Defaults are always serialized, so the generated types mark those fields as present.
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


class RunCreated(Payload):
    title: str
    parent_run_id: str | None = None
    triggering_message_id: str | None = None


class RunStatusChanged(Payload):
    status: str
    previous: str | None = None
    stub: bool = False


class RouterDecided(Payload):
    request_type: str
    complexity: Complexity
    confidence: float | None
    route: Literal["answer", "clarify", "run"]
    strategy: str | None
    fallback_used: bool


class TaskCreated(Payload):
    title: str
    complexity: Complexity | None = None
    depends_on: list[str] = []
    target_files: list[str] = []


class TaskClaimed(Payload):
    worker: str


class TaskStarted(Payload):
    worker: str


class ToolCalled(Payload):
    tool: str
    ok: bool = True
    summary: str | None = None


class LLMCallStarted(Payload):
    provider: str
    model: str
    purpose: str


class LLMCallCompleted(Payload):
    provider: str
    model: str
    purpose: str
    ok: bool
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    attempts: int
    error: str | None
    # sha256 of exactly what was sent and what came back (audit trail); None for a failed call
    # that returned nothing.
    request_sha256: str | None = None
    response_sha256: str | None = None
    # Answered from the response cache: no provider was called (PRD §15.2).
    replayed: bool = False


class ProviderFallback(Payload):
    from_provider: str
    to_provider: str
    reason: str


class CheckStarted(Payload):
    name: str


class CheckCompleted(Payload):
    name: str
    exit_code: int | None
    duration_ms: int | None


class ReviewStarted(Payload):
    reviewer: str


class ReviewCompleted(Payload):
    verdict: Literal["approved", "changes_requested", "blocked"]
    findings: int = 0


class TaskCompleted(Payload):
    summary: str | None = None


class TaskFailed(Payload):
    error: str


class TaskBlocked(Payload):
    reason: str


class DiffReady(Payload):
    files: list[str]


class RunCompleted(Payload):
    summary: str | None = None
    stub: bool = False


class RunFailed(Payload):
    error: str


class RunCancelled(Payload):
    reason: str | None = None


class AgentStarted(Payload):
    agent: str
    framework: Framework
    # llm | sequential | loop | parallel | custom | step | tools | graph | agent | crew (before D89)
    kind: str
    parent: str | None = None


class AgentFinished(Payload):
    agent: str
    framework: Framework
    ok: bool = True
    duration_ms: int | None = None


class CallbackFired(Payload):
    """One framework callback, e.g. LangGraph model_start or CrewAI step_callback."""

    framework: Framework
    hook: str
    agent: str
    detail: str | None = None


class SchemaValidated(Payload):
    agent: str
    schema_name: str
    status: Literal["valid", "repaired", "fallback"]
    errors: list[str] = []


class GuardrailTriggered(Payload):
    guardrail: str
    action: Literal["blocked", "repaired", "warned"]
    reason: str


# No longer written (D89 removed A2A); runs recorded before it keep these events.
class A2AMessage(Payload):
    """One side of an A2A exchange. The orchestrator (client) and the crew service (server)
    both record theirs; `exchange_id` joins them, `trace_id` shows they share one trace."""

    direction: Literal["sent", "received"]
    side: Literal["client", "server"]
    agent: str
    peer: str
    exchange_id: str
    a2a_task_id: str | None = None
    context_id: str | None = None
    task_state: str | None = None  # A2A TaskState: submitted | working | completed | failed
    trace_id: str | None = None
    duration_ms: int | None = None
    summary: str | None = None


class PromptVariantSelected(Payload):
    role: str
    variant: str


class MissionStatusChanged(Payload):
    status: str
    previous: str | None = None
    reason: str | None = None  # e.g. "applied", "stopped by the user"


class MilestoneStatusChanged(Payload):
    milestone_id: str  # the plan's milestone id
    title: str
    status: str


class FeatureStatusChanged(Payload):
    feature_id: str  # the plan's feature id
    title: str
    persona: str
    status: str
    attempts: int
    commit: str | None = None


class HandoffRecorded(Payload):
    feature_id: str
    persona: str
    model_used: str
    files_changed: list[str]
    tokens_in: int
    tokens_out: int
    cost_usd: float


class CheckpointCreated(Payload):
    commit: str
    label: str
    feature_id: str | None = None


class NeedRaised(Payload):
    need_id: str
    kind: str
    summary: str
    options: list[str]
    feature_id: str | None = None


class NeedAnswered(Payload):
    need_id: str
    action: str


class KeyRotated(Payload):
    """A connection's pool moved from one key to the next. Labels only, never the key."""

    connection: str
    from_key: str
    to_key: str
    reason: str


class BudgetWarning(Payload):
    """Spending reached 80% of a budget. `scope` is "mission" or a persona id."""

    scope: str
    spent_usd: float
    budget_usd: float
    percent: int


class Escalated(Payload):
    """A feature's last attempt moved to the persona's escalation model (PRD §10.5)."""

    persona: str
    feature_id: str
    attempt: int
    connection: str
    model: str
    reason: str


class ValidatorStarted(Payload):
    validator: str
    milestone_id: str  # the plan's milestone id
    round: int


class ValidatorReported(Payload):
    validator: str
    milestone_id: str
    round: int
    verdict: Literal["pass", "fail", "needs_user"]
    findings: int
    blocking: int  # findings of severity major or critical


class AttemptRejected(Payload):
    """An attempt at a feature was turned down, and the feature goes back to pending. `detail`
    is the short reason ("no files were changed", "the quick check failed", "provider outage");
    `feedback` is what the next attempt is told (cut to 500 characters). An outage is not the
    agent's fault, so it is not counted as an attempt (`counted` is False)."""

    feature_id: str
    attempt: int
    detail: str
    feedback: str | None = None
    counted: bool = True


PAYLOADS: dict[EventType, type[Payload]] = {
    EventType.RUN_CREATED: RunCreated,
    EventType.RUN_STATUS_CHANGED: RunStatusChanged,
    EventType.ROUTER_DECIDED: RouterDecided,
    EventType.TASK_CREATED: TaskCreated,
    EventType.TASK_CLAIMED: TaskClaimed,
    EventType.TASK_STARTED: TaskStarted,
    EventType.TOOL_CALLED: ToolCalled,
    EventType.LLM_CALL_STARTED: LLMCallStarted,
    EventType.LLM_CALL_COMPLETED: LLMCallCompleted,
    EventType.PROVIDER_FALLBACK: ProviderFallback,
    EventType.CHECK_STARTED: CheckStarted,
    EventType.CHECK_COMPLETED: CheckCompleted,
    EventType.REVIEW_STARTED: ReviewStarted,
    EventType.REVIEW_COMPLETED: ReviewCompleted,
    EventType.TASK_COMPLETED: TaskCompleted,
    EventType.TASK_FAILED: TaskFailed,
    EventType.TASK_BLOCKED: TaskBlocked,
    EventType.DIFF_READY: DiffReady,
    EventType.RUN_COMPLETED: RunCompleted,
    EventType.RUN_FAILED: RunFailed,
    EventType.RUN_CANCELLED: RunCancelled,
    EventType.AGENT_STARTED: AgentStarted,
    EventType.AGENT_FINISHED: AgentFinished,
    EventType.CALLBACK_FIRED: CallbackFired,
    EventType.SCHEMA_VALIDATED: SchemaValidated,
    EventType.GUARDRAIL_TRIGGERED: GuardrailTriggered,
    EventType.A2A_MESSAGE: A2AMessage,
    EventType.PROMPT_VARIANT_SELECTED: PromptVariantSelected,
    EventType.MISSION_STATUS_CHANGED: MissionStatusChanged,
    EventType.MILESTONE_STATUS_CHANGED: MilestoneStatusChanged,
    EventType.FEATURE_STATUS_CHANGED: FeatureStatusChanged,
    EventType.HANDOFF_RECORDED: HandoffRecorded,
    EventType.CHECKPOINT_CREATED: CheckpointCreated,
    EventType.NEED_RAISED: NeedRaised,
    EventType.NEED_ANSWERED: NeedAnswered,
    EventType.KEY_ROTATED: KeyRotated,
    EventType.BUDGET_WARNING: BudgetWarning,
    EventType.ESCALATED: Escalated,
    EventType.VALIDATOR_STARTED: ValidatorStarted,
    EventType.VALIDATOR_REPORTED: ValidatorReported,
    EventType.ATTEMPT_REJECTED: AttemptRejected,
}
