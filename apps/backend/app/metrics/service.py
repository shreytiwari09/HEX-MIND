"""Metrics (PRD §14.1, §14.3): what a project's missions cost, how long they took and how the
process behaved, computed from stored data only (`llm_calls`, the event log, features, validator
reports). Nothing is estimated here beyond what the provider layer already recorded.

Where a figure cannot be measured it is `None`, never a guess: the false-positive rate of the
validators needs ground truth that does not exist, and edit-format compliance needs the edit-format
layer (deferred, D45).
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AgentEvent,
    FeatureRow,
    LLMCall,
    Milestone,
    Mission,
    ValidatorReportRow,
)
from app.missions.validators import SECRET_SCAN

PROCESS_EVENTS = {
    "provider_fallback": "fallbacks",
    "key_rotated": "key_rotations",
    "escalated": "escalations",
    "budget_warning": "budget_warnings",
    "guardrail_triggered": "guardrail_triggers",
    "need_raised": "needs_raised",
}


def _num(value: Any) -> float:
    return float(value) if value is not None else 0.0


@dataclass(frozen=True)
class Scope:
    mission_ids: list[uuid.UUID]
    run_ids: list[uuid.UUID]


async def scope_for(
    session: AsyncSession, *, project_id: uuid.UUID | None, mission_id: uuid.UUID | None
) -> Scope:
    query = select(Mission.id, Mission.run_id)
    if mission_id is not None:
        query = query.where(Mission.id == mission_id)
    elif project_id is not None:
        query = query.where(Mission.project_id == project_id)
    rows = (await session.execute(query)).all()
    return Scope([r.id for r in rows], [r.run_id for r in rows])


@dataclass
class _Totals:
    """What a set of model calls adds up to; the sums are made here so costs stay exact."""

    calls: int = 0
    failed: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: Decimal | None = None  # None until a call with a known price is added
    latency_ms: int = 0
    replayed: int = 0

    def add(self, call: Any) -> None:
        self.calls += 1
        self.failed += call.error is not None
        self.input_tokens += call.input_tokens or 0
        self.output_tokens += call.output_tokens or 0
        if call.est_cost_usd is not None:
            self.cost = (self.cost or Decimal(0)) + call.est_cost_usd
        self.latency_ms += call.latency_ms
        self.replayed += bool(call.replayed)

    @property
    def avg_latency_ms(self) -> float:
        return self.latency_ms / self.calls if self.calls else 0.0


def _by_cost(groups: dict[Any, _Totals]) -> list[tuple[Any, _Totals]]:
    """Dearest first; groups with no known price last."""
    return sorted(groups.items(), key=lambda kv: (kv[1].cost is None, -(kv[1].cost or 0)))


def _group(groups: list[tuple[Any, _Totals]], key_names: tuple[str, ...]) -> list[dict[str, Any]]:
    out = []
    for key, t in groups:
        key = key if isinstance(key, tuple) else (key,)
        out.append(
            {
                **dict(zip(key_names, key, strict=True)),
                "calls": t.calls,
                "failed": t.failed,
                "input_tokens": t.input_tokens,
                "output_tokens": t.output_tokens,
                "cost_usd": _num(t.cost),
                "avg_latency_ms": round(t.avg_latency_ms),
            }
        )
    return out


def percentile(values: list[int], p: float) -> float | None:
    """Linear interpolation between the closest ranks (what SQL's percentile_cont does)."""
    if not values:
        return None
    ordered = sorted(values)
    position = p * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


async def compute(session: AsyncSession, scope: Scope) -> dict[str, Any]:
    runs = scope.run_ids
    # ---- model calls (summed here, not in SQL: costs are exact decimals)
    calls = (await session.scalars(select(LLMCall).where(LLMCall.run_id.in_(runs)))).all()
    total = _Totals()
    persona_totals: dict[Any, _Totals] = {}
    model_totals: dict[Any, _Totals] = {}
    cost_by_run: dict[uuid.UUID, Decimal] = {}
    for call in calls:
        total.add(call)
        persona_totals.setdefault(call.persona_id, _Totals()).add(call)
        model_totals.setdefault((call.provider, call.model), _Totals()).add(call)
        cost_by_run[call.run_id] = cost_by_run.get(call.run_id, Decimal(0)) + (
            call.est_cost_usd or Decimal(0)
        )
    answered = [c.latency_ms for c in calls if c.error is None]
    percentiles = (percentile(answered, 0.5), percentile(answered, 0.95))
    unpriced = sum(1 for c in calls if c.error is None and c.est_cost_usd is None)
    by_persona = _by_cost(persona_totals)
    by_model = _by_cost(model_totals)

    # ---- the missions themselves
    missions = list(await session.scalars(select(Mission).where(Mission.id.in_(scope.mission_ids))))
    statuses: dict[str, int] = {}
    for m in missions:
        statuses[m.status] = statuses.get(m.status, 0) + 1
    durations = [
        (m.finished_at - m.started_at).total_seconds()
        for m in missions
        if m.started_at and m.finished_at
    ]
    by_variant: dict[str | None, dict[str, Any]] = {}
    for m in missions:
        entry = by_variant.setdefault(
            m.variant_id,
            {"variant_id": m.variant_id, "missions": 0, "completed": 0, "cost_usd": 0.0},
        )
        entry["missions"] += 1
        entry["completed"] += m.status in ("completed", "applied", "kept")
        entry["cost_usd"] += _num(cost_by_run.get(m.run_id))

    # ---- features and retries
    features = list(
        await session.scalars(
            select(FeatureRow).where(FeatureRow.mission_id.in_(scope.mission_ids))
        )
    )
    feature_status: dict[str, int] = {}
    for f in features:
        feature_status[f.status] = feature_status.get(f.status, 0) + 1
    attempts = sum(f.attempts for f in features)
    retried = sum(1 for f in features if f.attempts > 1)

    # ---- process events
    event_counts = dict(
        (
            await session.execute(
                select(AgentEvent.type, func.count())
                .where(AgentEvent.run_id.in_(runs), AgentEvent.type.in_(list(PROCESS_EVENTS)))
                .group_by(AgentEvent.type)
            )
        ).all()
    )
    process = {name: int(event_counts.get(event, 0)) for event, name in PROCESS_EVENTS.items()}
    guardrails: dict[str, int] = {}
    for payload in await session.scalars(
        select(AgentEvent.payload).where(
            AgentEvent.run_id.in_(runs), AgentEvent.type == "guardrail_triggered"
        )
    ):
        name = str(payload.get("guardrail", "unknown"))
        guardrails[name] = guardrails.get(name, 0) + 1

    # ---- validators: how often they found something, and whether it was then fixed
    reports = (
        await session.execute(
            select(
                ValidatorReportRow.milestone_id,
                ValidatorReportRow.validator,
                ValidatorReportRow.round,
                ValidatorReportRow.verdict,
                ValidatorReportRow.data,
            )
            .where(
                ValidatorReportRow.mission_id.in_(scope.mission_ids),
                # Recorded only when it finds something, so it would inflate the catch rate.
                ValidatorReportRow.validator != SECRET_SCAN,
            )
            .order_by(ValidatorReportRow.milestone_id, ValidatorReportRow.round)
        )
    ).all()
    milestones = await session.scalar(
        select(func.count()).where(Milestone.mission_id.in_(scope.mission_ids))
    )
    first_round: dict[tuple[Any, str], str] = {}
    last_round: dict[tuple[Any, str], str] = {}
    for r in reports:
        # It did check: it left a critical problem it could not prove to the user.
        asked = any(f.get("needs_decision") for f in r.data.get("findings", []))
        verdict = "asked_user" if r.verdict == "needs_user" and asked else r.verdict
        first_round.setdefault((r.milestone_id, r.validator), verdict)
        last_round[(r.milestone_id, r.validator)] = r.verdict
    checked = len(first_round)
    caught = [k for k, v in first_round.items() if v == "fail"]
    fixed = [k for k in caught if last_round[k] == "pass"]
    validators = {
        "milestones": int(milestones or 0),
        "checks": checked,  # a validator's look at a milestone
        "caught": len(caught),  # found something blocking in the first round
        "caught_and_fixed": len(fixed),  # ...and passed after the builder reworked it
        "unavailable": sum(1 for v in first_round.values() if v == "needs_user"),
        "catch_rate": round(len(caught) / checked, 4) if checked else None,
        # Needs ground truth (was a finding really a problem?): not measurable from the record.
        "false_positive_rate": None,
    }

    return {
        "missions": {
            "count": len(missions),
            "by_status": statuses,
            "avg_duration_s": round(sum(durations) / len(durations), 1) if durations else None,
        },
        "calls": {
            "count": total.calls,
            "failed": total.failed,
            "error_rate": round(total.failed / total.calls, 4) if total.calls else None,
            "input_tokens": int(total.input_tokens or 0),
            "output_tokens": int(total.output_tokens or 0),
            "cost_usd": _num(total.cost),
            "replayed": int(total.replayed or 0),  # answered from the response cache (D60)
            "without_cost": int(unpriced or 0),  # answered, but no price known (e.g. local models)
            "avg_latency_ms": round(total.avg_latency_ms),
            "p50_latency_ms": round(percentiles[0]) if percentiles[0] is not None else None,
            "p95_latency_ms": round(percentiles[1]) if percentiles[1] is not None else None,
        },
        "by_persona": _group(by_persona, ("persona",)),
        "by_model": _group(by_model, ("provider", "model")),
        "by_variant": sorted(
            by_variant.values(), key=lambda v: (v["variant_id"] is None, v["variant_id"] or "")
        ),
        "features": {
            "by_status": feature_status,
            "attempts": attempts,
            "retried": retried,
            "first_try_rate": (
                round(
                    sum(1 for f in features if f.status == "done" and f.attempts <= 1)
                    / len(features),
                    4,
                )
                if features
                else None
            ),
        },
        "process": {**process, "guardrails": guardrails},
        "validators": validators,
        "edit_format_compliance": None,  # the edit-format layer is deferred (D45)
    }
