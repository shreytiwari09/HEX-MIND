"""The report of one mission (PRD D94): what the team did, how long it took, what it cost.

Everything here is read from what was recorded: the mission's rows, its event log, `llm_calls`
and git. A number that was not recorded is `None` (shown as "unknown"), never zero and never an
estimate. Calls whose model has no known price are counted and stated, not priced at 0. Times
come from event timestamps and the `needs` table; tokens and cost come from `llm_calls`, added
up here as exact decimals.

`build_report` reads everything in one short transaction (SQLite's write lock is held by every
transaction, see db/session.py), ends it, and only then does the slow work (git).
"""

import re
import statistics
import uuid
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, PlainSerializer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import uptime
from app.db import money
from app.db.models import (
    AgentEvent,
    Checkpoint,
    FeatureRow,
    HandoffRow,
    LLMCall,
    Milestone,
    Mission,
    Need,
    Run,
    ValidatorReportRow,
)
from app.db.session import release
from app.events.schema import EventType
from app.missions.models import Handoff
from app.missions.recovery import REASON as RESTART_REASON
from app.missions.service import VALIDATION_NEEDS
from app.workspace import git

REAL_AGENT_KINDS = ("agent", "llm")  # not the graph's own steps (attempt, gate, validate ...)
TERMINAL_FEATURE = ("done", "failed", "skipped")
MISSION_NOT_STARTED = ("draft", "scoping", "awaiting_approval")
MISSION_FILES = ".hex/"
# Events the report reads (the log also holds many callback and model-call events it does not).
EVENT_TYPES = [
    EventType.AGENT_STARTED,
    EventType.AGENT_FINISHED,
    EventType.TOOL_CALLED,
    EventType.CHECK_COMPLETED,
    EventType.FEATURE_STATUS_CHANGED,
    EventType.MISSION_STATUS_CHANGED,
    EventType.ATTEMPT_REJECTED,
    EventType.ESCALATED,
    EventType.PROVIDER_FALLBACK,
    EventType.KEY_ROTATED,
    EventType.GUARDRAIL_TRIGGERED,
    EventType.BUDGET_WARNING,
    EventType.NEED_RAISED,
]


# Money leaves as the exact decimal text ("0.0000001", never "1E-7" or a float).
Cost = Annotated[Decimal, PlainSerializer(lambda d: f"{d:f}", return_type=str, when_used="json")]


def _norm(name: str) -> str:
    """Agent names as the telemetry writes them (validators' names have non-word characters
    replaced)."""
    return re.sub(r"\W", "_", name)


# ---------- the report ----------


class Summary(BaseModel):
    mission_id: uuid.UUID
    title: str
    idea: str
    status: str
    models_used: list[str]
    created_at: datetime
    started_at: datetime | None
    # recorded: Mission.started_at; first_running_event / first_event: older missions, where it
    # was never written; none: the mission has not started.
    started_at_source: Literal["recorded", "first_running_event", "first_event", "none"]
    finished_at: datetime | None
    wall_s: float | None  # start to finish (or to now while it is still open)
    waiting_s: float | None  # time the mission waited for the user ("Needs you")
    waiting_open: int  # needs with no recorded answer time, counted up to the end
    paused_s: float | None
    active_s: float | None  # wall - waiting - paused
    backend_started_at: datetime
    backend_uptime_s: float
    backend_restarts: int | None  # restarts that interrupted this mission while it ran
    notes: list[str] = Field(default_factory=list)


class AgentRow(BaseModel):
    agent: str
    persona: str | None
    # agent: from agent events; calls: has model calls but no agent events; grouped: older calls
    # with no agent id, grouped by persona or purpose.
    source: Literal["agent", "calls", "grouped"]
    runs: int
    finished_runs: int
    time_s: float | None  # sum of finished runs; None when none finished (unknown, not 0)
    calls: int
    tokens_in: int | None
    tokens_cached: int | None  # None: no call reported it
    tokens_out: int | None
    cost_usd: Cost
    priced_calls: int  # successful calls whose price is known
    unpriced_calls: int
    files_changed: list[str]
    tools: dict[str, int]
    skills_loaded: list[str]


class CheckRow(BaseModel):
    name: str
    exit_code: int | None
    duration_ms: int | None


class RejectedAttempt(BaseModel):
    attempt: int
    detail: str
    feedback: str | None
    counted: bool


class FeatureReport(BaseModel):
    key: str
    title: str
    milestone: str
    persona: str
    outcome: str  # the feature's status now
    attempts: int
    elapsed_s: float | None  # first in_progress to the last done/failed/skipped
    checks: list[CheckRow]
    rejected: list[RejectedAttempt]


class ValidatorRow(BaseModel):
    validator: str
    round: int
    verdict: str
    findings: int
    blocking: int


class MilestoneReport(BaseModel):
    key: str
    title: str
    status: str
    validators: list[str]
    rounds: int
    reports: list[ValidatorRow]
    answers: list[str]  # what the user chose when a milestone's validation failed


class ModelRow(BaseModel):
    provider: str
    model: str
    calls: int
    errors: int
    tokens_in: int | None
    tokens_cached: int | None
    tokens_out: int | None
    cost_usd: Cost
    priced_calls: int
    unpriced_calls: int
    median_latency_ms: int | None
    fallbacks: int
    replayed: int


class Totals(BaseModel):
    calls: int
    errors: int
    tokens_in: int | None
    tokens_cached: int | None
    tokens_out: int | None
    cost_usd: Cost
    unpriced_calls: int  # successful calls with no known price: their cost is not in cost_usd
    replayed: int


class ProcessCounts(BaseModel):
    escalations: int
    provider_fallbacks: int
    key_rotations: int
    guardrail_triggers: int
    budget_warnings: list[str]
    rejected_attempts: int  # counted against a feature's attempts
    provider_outages: int  # not counted as attempts
    needs_raised: dict[str, int]


class CheckpointRow(BaseModel):
    commit: str
    label: str
    created_at: datetime


class ChangedFile(BaseModel):
    path: str
    change_type: str | None  # None when taken from handoffs (they list paths only)


class Changes(BaseModel):
    source: str  # where the file list comes from, in words
    files: list[ChangedFile]
    mission_files_hidden: int
    checkpoints: list[CheckpointRow]
    apply_state: str | None
    apply_commit: str | None
    apply_files: int | None


class MissionReport(BaseModel):
    generated_at: datetime
    summary: Summary
    totals: Totals
    agents: list[AgentRow]
    features: list[FeatureReport]
    milestones: list[MilestoneReport]
    models: list[ModelRow]
    process: ProcessCounts
    changes: Changes


class ReportNotFound(LookupError):
    pass


# ---------- helpers ----------


def _seconds(delta: Any) -> float:
    return round(delta.total_seconds(), 1)


def _union(intervals: list[tuple[datetime, datetime]]) -> float:
    """Total length of intervals, overlaps counted once."""
    total, current_end, current_start = 0.0, None, None
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if current_end is None or start > current_end:
            if current_end is not None and current_start is not None:
                total += (current_end - current_start).total_seconds()
            current_start, current_end = start, end
        elif end > current_end:
            current_end = end
    if current_end is not None and current_start is not None:
        total += (current_end - current_start).total_seconds()
    return total


def _priced(group: list[Any]) -> int:
    return sum(1 for c in group if c.error is None and c.est_cost_usd is not None)


def _sum_known(values: list[int | None]) -> int | None:
    known = [v for v in values if v is not None]
    return sum(known) if known else None


def _clip(start: datetime, end: datetime, lo: datetime, hi: datetime) -> tuple[datetime, datetime]:
    return max(start, lo), min(end, hi)


# ---------- build ----------


async def build_report(session: AsyncSession, mission_id: uuid.UUID) -> MissionReport:
    """Read everything the report needs (one short transaction), then add up. Raises
    `ReportNotFound` for an unknown mission."""
    mission = await session.get(Mission, mission_id)
    if mission is None:
        raise ReportNotFound(str(mission_id))
    run = await session.get(Run, mission.run_id)
    assert run is not None
    milestones = list(
        await session.scalars(
            select(Milestone).where(Milestone.mission_id == mission_id).order_by(Milestone.position)
        )
    )
    features = list(
        await session.scalars(
            select(FeatureRow)
            .where(FeatureRow.mission_id == mission_id)
            .order_by(FeatureRow.position)
        )
    )
    needs = list(
        await session.scalars(
            select(Need).where(Need.mission_id == mission_id).order_by(Need.created_at)
        )
    )
    handoffs = list(
        await session.scalars(
            select(HandoffRow)
            .where(HandoffRow.mission_id == mission_id)
            .order_by(HandoffRow.created_at)
        )
    )
    validator_rows = list(
        await session.scalars(
            select(ValidatorReportRow)
            .where(ValidatorReportRow.mission_id == mission_id)
            .order_by(ValidatorReportRow.created_at)
        )
    )
    checkpoints = list(
        await session.scalars(
            select(Checkpoint)
            .where(Checkpoint.mission_id == mission_id)
            .order_by(Checkpoint.created_at)
        )
    )
    calls = (
        await session.execute(
            select(
                LLMCall.agent_id,
                LLMCall.persona_id,
                LLMCall.purpose,
                LLMCall.provider,
                LLMCall.model,
                LLMCall.input_tokens,
                LLMCall.cached_input_tokens,
                LLMCall.output_tokens,
                LLMCall.est_cost_usd,
                LLMCall.latency_ms,
                LLMCall.error,
                LLMCall.fallback_from,
                LLMCall.replayed,
            ).where(LLMCall.run_id == run.id)
        )
    ).all()
    events = (
        await session.execute(
            select(
                AgentEvent.seq,
                AgentEvent.type,
                AgentEvent.agent_id,
                AgentEvent.payload,
                AgentEvent.ts,
            )
            .where(AgentEvent.run_id == run.id, AgentEvent.type.in_([t.value for t in EVENT_TYPES]))
            .order_by(AgentEvent.seq)
        )
    ).all()
    first_event_ts = await session.scalar(
        select(AgentEvent.ts).where(AgentEvent.run_id == run.id).order_by(AgentEvent.seq).limit(1)
    )
    await release(session)  # everything is read: nothing below needs the database lock

    now = datetime.now(UTC)
    summary = _summary(mission, events, first_event_ts, needs, calls, now)
    agents = _agents(events, calls, handoffs, features)
    feature_reports = _features(features, milestones, events)
    milestone_reports = _milestones(milestones, validator_rows, needs)
    models = _models(calls)
    process = _process(events, needs)
    changes = await _changes(mission, run, handoffs, checkpoints)
    return MissionReport(
        generated_at=now,
        summary=summary,
        totals=_totals(calls),
        agents=agents,
        features=feature_reports,
        milestones=milestone_reports,
        models=models,
        process=process,
        changes=changes,
    )


def _summary(
    mission: Mission,
    events: list[Any],
    first_event_ts: datetime | None,
    needs: list[Need],
    calls: list[Any],
    now: datetime,
) -> Summary:
    notes: list[str] = []
    status_events = [e for e in events if e.type == EventType.MISSION_STATUS_CHANGED.value]
    started, source = mission.started_at, "recorded"
    if started is None and mission.status not in MISSION_NOT_STARTED:
        running = next((e.ts for e in status_events if e.payload.get("status") == "running"), None)
        if running is not None:
            started, source = running, "first_running_event"
            notes.append("The start time was not recorded; the first time the mission ran is used.")
        elif first_event_ts is not None:
            started, source = first_event_ts, "first_event"
            notes.append("The start time was not recorded; the first event of the run is used.")
    if started is None:
        source = "none"
    end = mission.finished_at or now
    wall = _seconds(end - started) if started is not None and end >= started else None

    waiting: float | None = None
    open_needs = 0
    paused: float | None = None
    active: float | None = None
    if wall is not None and started is not None:
        intervals = []
        for need in needs:
            if need.answered_at is None:
                open_needs += 1
            intervals.append(_clip(need.created_at, need.answered_at or end, started, end))
        waiting = round(_union(intervals), 1)
        if open_needs:
            notes.append(
                f"{open_needs} need(s) have no recorded answer time; their wait is counted up to "
                "the end of the mission."
            )
        paused_intervals = []
        for index, event in enumerate(status_events):
            if event.payload.get("status") != "paused" or event.payload.get("previous") == "paused":
                continue
            until = status_events[index + 1].ts if index + 1 < len(status_events) else end
            paused_intervals.append(_clip(event.ts, until, started, end))
        paused = round(_union(paused_intervals), 1)
        active = max(0.0, round(wall - waiting - paused, 1))

    restarts = sum(
        1
        for e in status_events
        if e.payload.get("status") == "paused" and e.payload.get("reason") == RESTART_REASON
    )
    if restarts:
        notes.append(
            "While the backend was down the mission is recorded as running, so that time is in "
            "the active time; it cannot be told apart."
        )
    if mission.finished_at is None and mission.status not in MISSION_NOT_STARTED:
        notes.append("The mission has not finished: times are counted up to now.")
    ok_calls = {(c.provider, c.model) for c in calls if c.error is None and c.provider != "none"}
    return Summary(
        mission_id=mission.id,
        title=mission.title,
        idea=mission.idea,
        status=mission.status,
        models_used=sorted(f"{p}/{m}" for p, m in ok_calls),
        created_at=mission.created_at,
        started_at=started,
        started_at_source=source,  # type: ignore[arg-type]
        finished_at=mission.finished_at,
        wall_s=wall,
        waiting_s=waiting,
        waiting_open=open_needs,
        paused_s=paused,
        active_s=active,
        backend_started_at=uptime.STARTED_AT,
        backend_uptime_s=uptime.uptime_s(),
        backend_restarts=restarts if status_events else None,
        notes=notes,
    )


def _totals(calls: list[Any]) -> Totals:
    return Totals(
        calls=len(calls),
        errors=sum(1 for c in calls if c.error is not None),
        tokens_in=_sum_known([c.input_tokens for c in calls]),
        tokens_cached=_sum_known([c.cached_input_tokens for c in calls]),
        tokens_out=_sum_known([c.output_tokens for c in calls]),
        cost_usd=money.total(c.est_cost_usd for c in calls),
        unpriced_calls=sum(1 for c in calls if c.error is None and c.est_cost_usd is None),
        replayed=sum(1 for c in calls if c.replayed),
    )


def _agents(
    events: list[Any], calls: list[Any], handoffs: list[HandoffRow], features: list[FeatureRow]
) -> list[AgentRow]:
    runs: Counter[str] = Counter()
    finished: Counter[str] = Counter()
    duration_ms: Counter[str] = Counter()
    tools: dict[str, Counter[str]] = {}
    skills: dict[str, set[str]] = {}
    for e in events:
        name = _norm(e.agent_id or e.payload.get("agent") or "")
        if e.type == EventType.AGENT_STARTED.value and e.payload.get("kind") in REAL_AGENT_KINDS:
            runs[name] += 1
    for e in events:
        name = _norm(e.agent_id or e.payload.get("agent") or "")
        if e.type == EventType.AGENT_FINISHED.value and name in runs:
            if e.payload.get("duration_ms") is not None:
                finished[name] += 1
                duration_ms[name] += int(e.payload["duration_ms"])
        elif e.type == EventType.TOOL_CALLED.value and e.agent_id:
            tool = str(e.payload.get("tool", "?"))
            tools.setdefault(_norm(e.agent_id), Counter())[tool] += 1
            if tool == "load_skill" and e.payload.get("ok"):
                skills.setdefault(_norm(e.agent_id), set()).add(
                    str(e.payload.get("summary", "")).partition(":")[0]
                )
    files: dict[str, list[str]] = {}
    for h in handoffs:  # the agent that built it is named <persona>_<attempt>
        agent = f"{h.persona_id}_{h.attempt:02d}"
        for path in Handoff.model_validate(h.data).files_changed:
            if path not in files.setdefault(agent, []):
                files[agent].append(path)
    personas = {f.persona_id for f in features}

    groups: dict[tuple[str, str], list[Any]] = {}
    for c in calls:
        if c.agent_id:
            groups.setdefault((_norm(c.agent_id), "calls"), []).append(c)
        else:
            groups.setdefault((c.persona_id or f"purpose: {c.purpose}", "grouped"), []).append(c)

    rows: list[AgentRow] = []
    names = set(runs) | {n for (n, kind) in groups if kind == "calls"}
    for name in sorted(names):
        group = groups.get((name, "calls"), [])
        persona = Counter(c.persona_id for c in group if c.persona_id).most_common(1)
        prefix = name.rsplit("_", 1)[0] if re.search(r"_\d\d$", name) else None
        rows.append(
            _agent_row(
                name,
                persona[0][0] if persona else (prefix if prefix in personas else None),
                "agent" if name in runs else "calls",
                runs[name],
                finished[name],
                duration_ms[name] / 1000 if finished[name] else None,
                group,
                files.get(name, []),
                dict(tools.get(name, {})),
                sorted(skills.get(name, set())),
            )
        )
    for (name, kind), group in sorted(groups.items()):
        if kind == "grouped":
            rows.append(
                _agent_row(name, group[0].persona_id, "grouped", 0, 0, None, group, [], {}, [])
            )
    return rows


def _agent_row(
    name: str,
    persona: str | None,
    source: str,
    runs: int,
    finished: int,
    time_s: float | None,
    group: list[Any],
    files: list[str],
    tools: dict[str, int],
    skills: list[str],
) -> AgentRow:
    return AgentRow(
        agent=name,
        persona=persona,
        source=source,  # type: ignore[arg-type]
        runs=runs,
        finished_runs=finished,
        time_s=round(time_s, 1) if time_s is not None else None,
        calls=len(group),
        tokens_in=_sum_known([c.input_tokens for c in group]),
        tokens_cached=_sum_known([c.cached_input_tokens for c in group]),
        tokens_out=_sum_known([c.output_tokens for c in group]),
        cost_usd=money.total(c.est_cost_usd for c in group),
        priced_calls=_priced(group),
        unpriced_calls=sum(1 for c in group if c.error is None and c.est_cost_usd is None),
        files_changed=files,
        tools=tools,
        skills_loaded=skills,
    )


def _features(
    features: list[FeatureRow], milestones: list[Milestone], events: list[Any]
) -> list[FeatureReport]:
    milestone_key = {m.id: m.key for m in milestones}
    first_started: dict[str, datetime] = {}
    last_end: dict[str, datetime] = {}
    checks: dict[str, list[CheckRow]] = {}
    rejected: dict[str, list[RejectedAttempt]] = {}
    current: str | None = None  # the feature being built (features are built one at a time)
    for e in events:
        if e.type == EventType.FEATURE_STATUS_CHANGED.value:
            key, status = e.payload["feature_id"], e.payload["status"]
            if status == "in_progress":
                first_started.setdefault(key, e.ts)
                current = key
            else:
                if current == key:
                    current = None
                if status in TERMINAL_FEATURE:
                    last_end[key] = e.ts
        elif e.type == EventType.CHECK_COMPLETED.value and current is not None:
            checks.setdefault(current, []).append(
                CheckRow(
                    name=e.payload["name"],
                    exit_code=e.payload.get("exit_code"),
                    duration_ms=e.payload.get("duration_ms"),
                )
            )
        elif e.type == EventType.ATTEMPT_REJECTED.value:
            rejected.setdefault(e.payload["feature_id"], []).append(
                RejectedAttempt(
                    attempt=e.payload["attempt"],
                    detail=e.payload["detail"],
                    feedback=e.payload.get("feedback"),
                    counted=e.payload.get("counted", True),
                )
            )
    out = []
    for f in features:
        start, end = first_started.get(f.key), last_end.get(f.key)
        elapsed = (
            _seconds(end - start)
            if start is not None
            and end is not None
            and end >= start
            and f.status in TERMINAL_FEATURE
            else None
        )
        out.append(
            FeatureReport(
                key=f.key,
                title=f.title,
                milestone=milestone_key.get(f.milestone_id, "?"),
                persona=f.persona_id,
                outcome=f.status,
                attempts=f.attempts,
                elapsed_s=elapsed,
                checks=checks.get(f.key, []),
                rejected=rejected.get(f.key, []),
            )
        )
    return out


def _milestones(
    milestones: list[Milestone], rows: list[ValidatorReportRow], needs: list[Need]
) -> list[MilestoneReport]:
    out = []
    for m in milestones:
        mine = [r for r in rows if r.milestone_id == m.id]
        answers = [
            f"{n.kind}: {(n.answer or {}).get('action', 'not answered')}"
            for n in needs
            if n.kind in VALIDATION_NEEDS and n.evidence.get("milestone_id") == m.key
        ]
        reports = []
        for r in mine:
            findings = r.data.get("findings", [])
            reports.append(
                ValidatorRow(
                    validator=r.validator,
                    round=r.round,
                    verdict=r.verdict,
                    findings=len(findings),
                    blocking=sum(1 for f in findings if f.get("severity") in ("major", "critical")),
                )
            )
        out.append(
            MilestoneReport(
                key=m.key,
                title=m.title,
                status=m.status,
                validators=list(m.validators),
                rounds=max((r.round for r in mine), default=0),
                reports=reports,
                answers=answers,
            )
        )
    return out


def _models(calls: list[Any]) -> list[ModelRow]:
    groups: dict[tuple[str, str], list[Any]] = {}
    for c in calls:
        groups.setdefault((c.provider, c.model), []).append(c)
    rows = []
    for (provider, model), group in groups.items():
        latencies = [c.latency_ms for c in group if c.error is None]
        rows.append(
            ModelRow(
                provider=provider,
                model=model,
                calls=len(group),
                errors=sum(1 for c in group if c.error is not None),
                tokens_in=_sum_known([c.input_tokens for c in group]),
                tokens_cached=_sum_known([c.cached_input_tokens for c in group]),
                tokens_out=_sum_known([c.output_tokens for c in group]),
                cost_usd=money.total(c.est_cost_usd for c in group),
                priced_calls=_priced(group),
                unpriced_calls=sum(1 for c in group if c.error is None and c.est_cost_usd is None),
                median_latency_ms=round(statistics.median(latencies)) if latencies else None,
                fallbacks=sum(1 for c in group if c.fallback_from),
                replayed=sum(1 for c in group if c.replayed),
            )
        )
    return sorted(rows, key=lambda r: (-r.cost_usd, -r.calls, r.provider, r.model))


def _process(events: list[Any], needs: list[Need]) -> ProcessCounts:
    def count(type: EventType) -> int:
        return sum(1 for e in events if e.type == type.value)

    rejections = [e for e in events if e.type == EventType.ATTEMPT_REJECTED.value]
    return ProcessCounts(
        escalations=count(EventType.ESCALATED),
        provider_fallbacks=count(EventType.PROVIDER_FALLBACK),
        key_rotations=count(EventType.KEY_ROTATED),
        guardrail_triggers=count(EventType.GUARDRAIL_TRIGGERED),
        budget_warnings=[
            f"{e.payload['scope']} at {e.payload['percent']}%"
            for e in events
            if e.type == EventType.BUDGET_WARNING.value
        ],
        rejected_attempts=sum(1 for e in rejections if e.payload.get("counted", True)),
        provider_outages=sum(1 for e in rejections if not e.payload.get("counted", True)),
        needs_raised=dict(Counter(n.kind for n in needs)),
    )


async def _changes(
    mission: Mission, run: Run, handoffs: list[HandoffRow], checkpoints: list[Checkpoint]
) -> Changes:
    files: list[ChangedFile] | None = None
    source = "unknown"
    hidden = 0
    worktree = Path(run.worktree_path) if run.worktree_path else None
    # Not while the mission runs: the diff stages files in the worktree an agent is writing to.
    if worktree is not None and run.base_commit and mission.status != "running":
        try:
            diff = await run_in_threadpool(_worktree_diff, worktree, run.base_commit)
            hidden = sum(1 for d in diff if d[0].startswith(MISSION_FILES))
            files = [
                ChangedFile(path=p, change_type=t)
                for p, t in diff
                if not p.startswith(MISSION_FILES)
            ]
            source = "git diff of the mission branch against where it started"
        except (git.GitError, OSError):
            files = None
    if files is None and handoffs:
        seen: list[str] = []
        for h in handoffs:
            for path in Handoff.model_validate(h.data).files_changed:
                if path not in seen:
                    seen.append(path)
        files = [ChangedFile(path=p, change_type=None) for p in seen]
        source = "the handoffs of the finished features (the working copy was not read)"
    record = mission.apply_record or {}
    return Changes(
        source=source,
        files=files or [],
        mission_files_hidden=hidden,
        checkpoints=[
            CheckpointRow(commit=c.commit, label=c.label, created_at=c.created_at)
            for c in checkpoints
        ],
        apply_state=record.get("state"),
        apply_commit=record.get("commit"),
        apply_files=len(record["files"]) if record.get("files") is not None else None,
    )


def _worktree_diff(worktree: Path, base: str) -> list[tuple[str, str]]:
    return [(d.path, d.change_type) for d in git.diff(worktree, base)]


# ---------- Markdown ----------


def fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return "unknown"
    total = round(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def fmt_cost(cost: Decimal | None, unpriced: int = 0) -> str:
    if cost is None:
        return "unknown"
    text = f"${cost:f}"
    return f"{text} (+{unpriced} unpriced)" if unpriced else text


def _group_cost(cost: Decimal, calls: int, priced: int, unpriced: int) -> str:
    """No call: nothing was spent. Calls but none priced: unknown, never $0."""
    if calls and not priced:
        return "unknown" + (f" ({unpriced} unpriced)" if unpriced else "")
    return fmt_cost(cost, unpriced)


def total_cost(totals: "Totals") -> Decimal | None:
    """The cost of the calls, or None (unknown) when no call had a known price."""
    priced = totals.calls - totals.errors - totals.unpriced_calls
    return totals.cost_usd if priced > 0 else None


def fmt_tokens(value: int | None) -> str:
    return "unknown" if value is None else f"{value:,}"


def _when(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S UTC") if value else "unknown"


def _cell(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    if not rows:
        return ["_None recorded._", ""]
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(" --- " for _ in headers) + "|"]
    lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
    return [*lines, ""]


_SOURCE_NOTE = {
    "agent": "",
    "calls": " (no agent events)",
    "grouped": " (calls without an agent id)",
}


def _tokens3(tokens_in: int | None, cached: int | None, tokens_out: int | None) -> str:
    return f"{fmt_tokens(tokens_in)} / {fmt_tokens(cached)} / {fmt_tokens(tokens_out)}"


def _check_text(check: CheckRow) -> str:
    code = "unknown" if check.exit_code is None else check.exit_code
    took = "unknown" if check.duration_ms is None else fmt_duration(check.duration_ms / 1000)
    return f"{check.name} exit {code} in {took}"


def _validator_text(row: ValidatorRow) -> str:
    return (
        f"{row.validator} round {row.round}: {row.verdict}, "
        f"{row.findings} finding(s), {row.blocking} blocking"
    )


def render_markdown(report: MissionReport) -> str:
    s, t = report.summary, report.totals
    out = [
        f"# Mission report: {s.title}",
        "",
        f"_Generated {_when(report.generated_at)}. Every figure is"
        ' read from what was recorded; "unknown" means it was not recorded._',
        "",
    ]
    out += ["## Summary", "", f"**Idea:** {s.idea}", ""]
    out += _table(
        ["Item", "Value"],
        [
            ["Status", s.status],
            ["Created", _when(s.created_at)],
            ["Started", f"{_when(s.started_at)} ({s.started_at_source.replace('_', ' ')})"],
            ["Finished", _when(s.finished_at)],
            ["Wall time", fmt_duration(s.wall_s)],
            ["Time waiting for you", fmt_duration(s.waiting_s)],
            ["Paused time", fmt_duration(s.paused_s)],
            ["Active time", fmt_duration(s.active_s)],
            ["Model calls", f"{t.calls} ({t.errors} failed)"],
            [
                "Tokens in / cached / out",
                _tokens3(t.tokens_in, t.tokens_cached, t.tokens_out),
            ],
            ["Cost", fmt_cost(total_cost(t))],
            ["Calls with no known price", t.unpriced_calls],
            ["Models used", ", ".join(s.models_used) or "none"],
            ["Backend uptime at report time", fmt_duration(s.backend_uptime_s)],
            [
                "Backend restarts that interrupted the mission",
                "unknown" if s.backend_restarts is None else s.backend_restarts,
            ],
        ],
    )
    if t.unpriced_calls:
        out += [
            f"{t.unpriced_calls} call(s) had no known price, so the cost above leaves them out.",
            "",
        ]
    out += [f"- {n}" for n in s.notes] + ([""] if s.notes else [])

    out += ["## Agents", ""]
    out += _table(
        [
            "Agent",
            "Persona",
            "Time",
            "Runs",
            "Calls",
            "Tokens in",
            "Cached",
            "Tokens out",
            "Cost",
            "Files",
            "Skills loaded",
            "Tools",
        ],
        [
            [
                a.agent + _SOURCE_NOTE[a.source],
                a.persona or "unknown",
                fmt_duration(a.time_s)
                + (
                    f" ({a.runs - a.finished_runs} unfinished)"
                    if a.runs > a.finished_runs and a.finished_runs
                    else ""
                ),
                a.runs if a.source != "grouped" else "unknown",
                a.calls,
                fmt_tokens(a.tokens_in),
                fmt_tokens(a.tokens_cached),
                fmt_tokens(a.tokens_out),
                _group_cost(a.cost_usd, a.calls, a.priced_calls, a.unpriced_calls),
                len(a.files_changed),
                ", ".join(a.skills_loaded) or "none",
                ", ".join(f"{k} x{v}" for k, v in sorted(a.tools.items())) or "none",
            ]
            for a in report.agents
        ],
    )

    out += ["## Features", ""]
    out += _table(
        ["Feature", "Persona", "Outcome", "Attempts", "Elapsed", "Checks"],
        [
            [
                f"{f.key}: {f.title}",
                f.persona,
                f.outcome,
                f.attempts,
                fmt_duration(f.elapsed_s),
                "; ".join(_check_text(c) for c in f.checks) or "none recorded",
            ]
            for f in report.features
        ],
    )
    rejected = [(f, r) for f in report.features for r in f.rejected]
    if rejected:
        out += ["### Rejected attempts", ""]
        out += _table(
            ["Feature", "Attempt", "Counted", "Why", "Feedback"],
            [
                [
                    f.key,
                    r.attempt,
                    "yes" if r.counted else "no (outage)",
                    r.detail,
                    r.feedback or "",
                ]
                for f, r in rejected
            ],
        )

    out += ["## Milestones", ""]
    out += _table(
        ["Milestone", "Status", "Rounds", "Validator reports", "Your answers"],
        [
            [
                f"{m.key}: {m.title}",
                m.status,
                m.rounds,
                "; ".join(_validator_text(r) for r in m.reports) or "none recorded",
                "; ".join(m.answers) or "none",
            ]
            for m in report.milestones
        ],
    )

    out += ["## Models", ""]
    out += _table(
        [
            "Provider / model",
            "Calls",
            "Errors",
            "Tokens in",
            "Cached",
            "Tokens out",
            "Cost",
            "Median latency",
            "Fallbacks",
        ],
        [
            [
                f"{m.provider} / {m.model}",
                m.calls,
                m.errors,
                fmt_tokens(m.tokens_in),
                fmt_tokens(m.tokens_cached),
                fmt_tokens(m.tokens_out),
                _group_cost(m.cost_usd, m.calls, m.priced_calls, m.unpriced_calls),
                f"{m.median_latency_ms} ms" if m.median_latency_ms is not None else "unknown",
                m.fallbacks,
            ]
            for m in report.models
        ],
    )

    p = report.process
    out += ["## Process", ""]
    out += _table(
        ["Event", "Count"],
        [
            ["Escalations to a stronger model", p.escalations],
            ["Provider fallbacks", p.provider_fallbacks],
            ["Key rotations", p.key_rotations],
            ["Guardrail triggers", p.guardrail_triggers],
            ["Budget warnings", ", ".join(p.budget_warnings) or 0],
            ["Rejected attempts (counted)", p.rejected_attempts],
            ["Provider outages (not counted)", p.provider_outages],
            [
                "Needs you raised",
                ", ".join(f"{k} x{v}" for k, v in sorted(p.needs_raised.items())) or 0,
            ],
        ],
    )

    c = report.changes
    out += ["## Changes", "", f"Source: {c.source}.", ""]
    out += _table(["File", "Change"], [[f.path, f.change_type or "unknown"] for f in c.files])
    if c.mission_files_hidden:
        out += [f"{c.mission_files_hidden} mission file(s) under `.hex/` are not listed.", ""]
    out += ["### Checkpoints", ""]
    out += _table(
        ["Commit", "Label", "When"],
        [[x.commit[:10], x.label, _when(x.created_at)] for x in c.checkpoints],
    )
    applied = c.apply_state or "not applied"
    out += [
        f"Apply state: {applied}"
        + (f", commit {c.apply_commit[:10]}" if c.apply_commit else "")
        + (f", {c.apply_files} file(s)" if c.apply_files is not None else "")
        + ".",
        "",
    ]
    return "\n".join(out).rstrip() + "\n"


def totals_text(report: MissionReport) -> str:
    """The main figures in one line (the "Report ready" chat message)."""
    s, t = report.summary, report.totals
    done = sum(1 for f in report.features if f.outcome == "done")
    cost = fmt_cost(total_cost(t))
    if t.unpriced_calls:
        cost += f" ({t.unpriced_calls} call(s) had no known price)"
    return (
        f"wall time {fmt_duration(s.wall_s)}, active time {fmt_duration(s.active_s)}; "
        f"{done} of {len(report.features)} features done; {t.calls} model calls; "
        f"{fmt_tokens(t.tokens_in)} tokens in, {fmt_tokens(t.tokens_out)} out; cost {cost}."
    )


async def report_markdown(
    sessionmaker: "async_sessionmaker[AsyncSession]", mission_id: uuid.UUID
) -> str:
    """Build and render a mission's report in a session of its own (for callers that hold none).
    Raises `ReportNotFound`."""
    async with sessionmaker() as session:
        return render_markdown(await build_report(session, mission_id))
