"""The mission report (PRD D94): what the builder adds up, what it leaves "unknown", the API
routes, the cached-token and agent columns, and the apply option. Most tests seed a mission's
rows and events directly, so every expected number is one this file wrote."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app import uptime
from app.db.models import (
    HandoffRow,
    LLMCall,
    Mission,
    Need,
    Run,
    ValidatorReportRow,
)
from app.events.log import EventType, append_event
from app.missions.models import Handoff
from app.missions.recovery import REASON as RESTART_REASON
from app.providers.anthropic import AnthropicAdapter
from app.providers.base import ChatMessage, Completion, LLMRequest
from app.providers.openai_compat import OpenAICompatAdapter
from app.providers.pricing import Pricing
from app.reports.mission_report import (
    ReportNotFound,
    build_report,
    fmt_duration,
    render_markdown,
)
from app.sandbox.runner import docker_available
from tests.conftest import ScriptedAdapter
from tests.test_missions import create, git_output, open_project

T0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


async def seed_mission(
    app: FastAPI,
    client: httpx.AsyncClient,
    repo: Path,
    *,
    status: str = "completed",
    started: float | None = 0,
    finished: float | None = 3600,
) -> uuid.UUID:
    """A mission from the API (so its worktree exists), with fixed start and end times."""
    project_id = await open_project(client, repo)
    mission_id = uuid.UUID((await create(client, project_id)).json()["id"])
    async with app.state.sessionmaker.begin() as session:
        mission = await session.get(Mission, mission_id)
        assert mission is not None
        mission.status = status
        mission.started_at = at(started) if started is not None else None
        mission.finished_at = at(finished) if finished is not None else None
    return mission_id


async def run_of(app: FastAPI, mission_id: uuid.UUID) -> uuid.UUID:
    async with app.state.sessionmaker() as session:
        mission = await session.get(Mission, mission_id)
        assert mission is not None
        return mission.run_id


async def emit(
    app: FastAPI,
    mission_id: uuid.UUID,
    events: list[tuple[float, EventType, str | None, dict[str, Any]]],
) -> None:
    """Events at fixed times: (seconds from T0, type, agent id, payload)."""
    run_id = await run_of(app, mission_id)
    async with app.state.sessionmaker.begin() as session:
        for seconds, type_, agent_id, payload in events:
            event = await append_event(session, run_id, type_, agent_id=agent_id, payload=payload)
            event.ts = at(seconds)


def started(name: str, kind: str = "agent") -> dict[str, Any]:
    return {"agent": name, "framework": "langgraph", "kind": kind, "parent": None}


def finished(name: str, ms: int | None) -> dict[str, Any]:
    return {"agent": name, "framework": "langgraph", "ok": True, "duration_ms": ms}


async def add_calls(app: FastAPI, mission_id: uuid.UUID, calls: list[dict[str, Any]]) -> None:
    run_id = await run_of(app, mission_id)
    async with app.state.sessionmaker.begin() as session:
        for call in calls:
            session.add(
                LLMCall(
                    run_id=run_id,
                    **{
                        "purpose": "coder",
                        "provider": "groq",
                        "model": "m1",
                        "latency_ms": 100,
                        **call,
                    },
                )
            )


async def report_of(app: FastAPI, mission_id: uuid.UUID):  # type: ignore[no-untyped-def]
    async with app.state.sessionmaker() as session:
        return await build_report(session, mission_id)


# ---------- the numbers ----------


async def test_tokens_and_cost_are_exact_and_an_unpriced_call_is_counted(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    await add_calls(
        app,
        mission_id,
        [
            {
                "agent_id": "backend_01",
                "persona_id": "backend",
                "input_tokens": 1000,
                "cached_input_tokens": 400,
                "output_tokens": 200,
                "est_cost_usd": Decimal("0.0012345"),
                "latency_ms": 100,
            },
            {
                "agent_id": "backend_01",
                "persona_id": "backend",
                "input_tokens": 500,
                "output_tokens": 100,
                "est_cost_usd": Decimal("0.0000001"),  # cached tokens not reported: unknown
                "latency_ms": 300,
            },
            {  # a model with no known price
                "agent_id": "backend_01",
                "persona_id": "backend",
                "provider": "free",
                "model": "x",
                "input_tokens": 10,
                "output_tokens": 5,
                "est_cost_usd": None,
            },
            {  # a failed call and the next provider taking over
                "agent_id": "backend_01",
                "persona_id": "backend",
                "input_tokens": None,
                "output_tokens": None,
                "est_cost_usd": None,
                "error": "boom",
                "latency_ms": 50,
            },
            {  # an older call with no agent id
                "persona_id": "pm",
                "purpose": "planner",
                "input_tokens": 7,
                "output_tokens": 3,
                "est_cost_usd": Decimal("0.5"),
                "fallback_from": "groq",
            },
        ],
    )

    report = await report_of(app, mission_id)

    t = report.totals
    assert (t.calls, t.errors, t.unpriced_calls) == (5, 1, 1)
    assert (t.tokens_in, t.tokens_cached, t.tokens_out) == (1517, 400, 308)
    assert t.cost_usd == Decimal("0.5012346")  # exact: no float rounding
    by_model = {(m.provider, m.model): m for m in report.models}
    groq = by_model[("groq", "m1")]
    assert (groq.calls, groq.errors, groq.fallbacks) == (4, 1, 1)
    assert groq.median_latency_ms == 100  # of the successful calls: 100, 300, 100 (older call)
    assert groq.cost_usd == Decimal("0.5012346") and groq.unpriced_calls == 0
    free = by_model[("free", "x")]
    assert free.unpriced_calls == 1 and free.priced_calls == 0
    rows = {a.agent: a for a in report.agents}
    backend = rows["backend_01"]
    assert backend.source == "calls"  # it has calls but no agent events
    assert (backend.calls, backend.tokens_in, backend.tokens_cached) == (4, 1510, 400)
    assert backend.cost_usd == Decimal("0.0012346") and backend.unpriced_calls == 1
    assert backend.time_s is None  # no agent_finished event: unknown, not 0
    older = rows["pm"]  # no agent id: grouped by persona, and labelled as such
    assert older.source == "grouped" and older.cost_usd == Decimal("0.5")

    markdown = render_markdown(report)
    assert "$0.5012346" in markdown and "1,517" in markdown
    assert "1 call(s) had no known price" in markdown
    assert "calls without an agent id" in markdown


async def test_nothing_is_priced_at_zero_when_no_call_has_a_price(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    await add_calls(
        app, mission_id, [{"agent_id": "backend_01", "est_cost_usd": None, "input_tokens": None}]
    )

    markdown = render_markdown(await report_of(app, mission_id))

    assert "| Cost | unknown |" in markdown
    assert "| Tokens in / cached / out | unknown / unknown / unknown |" in markdown


async def test_waiting_paused_and_active_time(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo, started=0, finished=3600)
    async with app.state.sessionmaker.begin() as session:
        for created, answered in ((600, 1200), (3000, None)):  # the second is never answered
            session.add(
                Need(
                    mission_id=mission_id,
                    kind="feature_failed",
                    summary="s",
                    status="answered" if answered else "open",
                    created_at=at(created),
                    answered_at=at(answered) if answered else None,
                )
            )
    status = EventType.MISSION_STATUS_CHANGED
    await emit(
        app,
        mission_id,
        [
            (0, status, None, {"status": "running", "previous": "awaiting_approval"}),
            (1800, status, None, {"status": "paused", "previous": "running", "reason": "by you"}),
            (2100, status, None, {"status": "running", "previous": "paused"}),
        ],
    )

    summary = (await report_of(app, mission_id)).summary

    assert summary.started_at_source == "recorded"
    assert summary.wall_s == 3600
    assert summary.waiting_s == 1200  # 600 answered + 600 up to the finish
    assert summary.waiting_open == 1  # and it says so
    assert summary.paused_s == 300
    assert summary.active_s == 2100  # 3600 - 1200 - 300
    assert summary.backend_restarts == 0
    assert summary.backend_started_at == uptime.STARTED_AT and summary.backend_uptime_s >= 0
    assert any("no recorded answer time" in n for n in summary.notes)


async def test_restarts_are_counted_from_the_pause_the_backend_wrote_at_startup(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    status = EventType.MISSION_STATUS_CHANGED
    await emit(
        app,
        mission_id,
        [
            (10, status, None, {"status": "running", "previous": None}),
            (
                20,
                status,
                None,
                {"status": "paused", "previous": "running", "reason": RESTART_REASON},
            ),
            (30, status, None, {"status": "running", "previous": "paused"}),
            (
                40,
                status,
                None,
                {"status": "paused", "previous": "running", "reason": RESTART_REASON},
            ),
            (50, status, None, {"status": "running", "previous": "paused"}),
            (60, status, None, {"status": "paused", "previous": "running", "reason": "by you"}),
        ],
    )

    summary = (await report_of(app, mission_id)).summary

    assert summary.backend_restarts == 2  # not the pause the user asked for


async def test_a_mission_without_a_recorded_start_says_how_its_start_was_found(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo, started=None, finished=1000)
    await emit(
        app,
        mission_id,
        [(100, EventType.MISSION_STATUS_CHANGED, None, {"status": "running", "previous": None})],
    )

    summary = (await report_of(app, mission_id)).summary

    assert summary.started_at_source == "first_running_event" and summary.wall_s == 900
    assert any("start time was not recorded" in n for n in summary.notes)


async def test_a_mission_that_has_not_started_has_no_times(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(
        app, client, repo, status="awaiting_approval", started=None, finished=None
    )

    report = await report_of(app, mission_id)
    markdown = render_markdown(report)

    s = report.summary
    assert (s.wall_s, s.waiting_s, s.paused_s, s.active_s) == (None, None, None, None)
    assert s.started_at_source == "none"
    assert "| Wall time | unknown |" in markdown and "| Active time | unknown |" in markdown
    assert report.agents == [] and report.totals.calls == 0


# ---------- per agent, feature and milestone ----------


async def test_agent_time_counts_only_real_agents_and_never_invents_a_missing_one(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    start, end = EventType.AGENT_STARTED, EventType.AGENT_FINISHED
    await emit(
        app,
        mission_id,
        [
            (1, start, "mission", started("mission", "graph")),
            (2, start, "attempt", started("attempt", "step")),  # graph steps are not agents
            (3, start, "backend_01", started("backend_01")),
            (4, end, "backend_01", finished("backend_01", 10_000)),
            (5, start, "backend_01", started("backend_01")),  # the same agent runs again
            (6, end, "backend_01", finished("backend_01", 20_000)),
            (7, end, "attempt", finished("attempt", 99_999)),
            (8, start, "gate", started("gate", "step")),
            (9, end, "gate", finished("gate", 88_888)),
            (10, start, "review-x", started("review_x", "llm")),
            (11, end, "review_x", finished("review_x", 4_000)),
            (12, start, "qa_01", started("qa_01")),  # never finished: unknown
            (13, EventType.TOOL_CALLED, "backend_01", {"tool": "read_file", "ok": True}),
            (14, EventType.TOOL_CALLED, "backend_01", {"tool": "read_file", "ok": True}),
            (
                15,
                EventType.TOOL_CALLED,
                "backend_01",
                {"tool": "load_skill", "ok": True, "summary": "coding-standards: loaded"},
            ),
        ],
    )
    handoff = Handoff(
        feature_id="todo-api",
        persona_id="backend",
        model_used="groq:m1",
        files_changed=["src/a.js", "src/b.js"],
        procedures_followed=True,
    )
    async with app.state.sessionmaker.begin() as session:
        from app.db.models import FeatureRow

        feature = await session.scalar(
            select(FeatureRow).where(
                FeatureRow.mission_id == mission_id, FeatureRow.key == "todo-api"
            )
        )
        assert feature is not None
        session.add(
            HandoffRow(
                mission_id=mission_id,
                feature_id=feature.id,
                persona_id="backend",
                attempt=1,
                data=handoff.model_dump(mode="json"),
            )
        )
    await add_calls(
        app,
        mission_id,
        [
            {"agent_id": "backend_01", "persona_id": "backend", "input_tokens": 5},
            {"agent_id": "review-x", "persona_id": "code-reviewer", "input_tokens": 3},
        ],
    )

    report = await report_of(app, mission_id)

    rows = {a.agent: a for a in report.agents}
    assert set(rows) == {"backend_01", "review_x", "qa_01"}  # no mission, attempt or gate
    backend = rows["backend_01"]
    assert (backend.runs, backend.finished_runs, backend.time_s) == (2, 2, 30.0)
    assert backend.persona == "backend" and backend.source == "agent"
    assert backend.tools == {"read_file": 2, "load_skill": 1}
    assert backend.skills_loaded == ["coding-standards"]
    assert backend.files_changed == ["src/a.js", "src/b.js"]  # from the handoff, i.e. from git
    assert backend.calls == 1 and backend.tokens_in == 5
    review = rows["review_x"]  # the call's agent id "review-x" joins the event's "review_x"
    assert (review.time_s, review.calls, review.persona) == (4.0, 1, "code-reviewer")
    qa = rows["qa_01"]
    assert (qa.runs, qa.finished_runs, qa.time_s) == (1, 0, None)
    markdown = render_markdown(report)
    assert "qa_01" in markdown and "| unknown |" in markdown
    assert "| attempt " not in markdown


async def test_a_feature_shows_its_checks_and_why_attempts_were_rejected(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    feature = EventType.FEATURE_STATUS_CHANGED

    def status(value: str, attempts: int) -> dict[str, Any]:
        return {
            "feature_id": "todo-api",
            "title": "Todo API",
            "persona": "backend",
            "status": value,
            "attempts": attempts,
            "commit": None,
        }

    await emit(
        app,
        mission_id,
        [
            (100, feature, None, status("in_progress", 0)),
            (
                150,
                EventType.CHECK_COMPLETED,
                "sandbox",
                {"name": "test", "exit_code": 1, "duration_ms": 4200},
            ),
            (
                151,
                EventType.ATTEMPT_REJECTED,
                None,
                {
                    "feature_id": "todo-api",
                    "attempt": 1,
                    "detail": "the quick check failed",
                    "feedback": "1 test failed",
                    "counted": True,
                },
            ),
            (152, feature, None, status("pending", 1)),
            (200, feature, None, status("in_progress", 1)),
            (
                260,
                EventType.CHECK_COMPLETED,
                "sandbox",
                {"name": "test", "exit_code": 0, "duration_ms": 3000},
            ),
            (270, feature, None, status("done", 2)),
            (  # a check outside any feature (a validator's) belongs to none of them
                400,
                EventType.CHECK_COMPLETED,
                "sandbox",
                {"name": "test", "exit_code": 0, "duration_ms": 1},
            ),
        ],
    )

    report = await report_of(app, mission_id)

    api = next(f for f in report.features if f.key == "todo-api")
    assert (api.outcome, api.elapsed_s) == ("pending", None)  # still pending in the table
    assert [(c.exit_code, c.duration_ms) for c in api.checks] == [(1, 4200), (0, 3000)]
    [rejection] = api.rejected
    assert (rejection.attempt, rejection.detail, rejection.counted) == (
        1,
        "the quick check failed",
        True,
    )
    assert report.process.rejected_attempts == 1 and report.process.provider_outages == 0
    # Mark it done as the runner would, and the elapsed time is first in_progress to done.
    async with app.state.sessionmaker.begin() as session:
        from app.db.models import FeatureRow

        row = await session.scalar(
            select(FeatureRow).where(
                FeatureRow.mission_id == mission_id, FeatureRow.key == "todo-api"
            )
        )
        assert row is not None
        row.status, row.attempts = "done", 2
    api = next(f for f in (await report_of(app, mission_id)).features if f.key == "todo-api")
    assert (api.outcome, api.attempts, api.elapsed_s) == ("done", 2, 170.0)
    assert "the quick check failed" in render_markdown(await report_of(app, mission_id))


async def test_milestones_show_validator_verdicts_and_the_users_answers(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    async with app.state.sessionmaker.begin() as session:
        from app.db.models import Milestone

        milestone = await session.scalar(
            select(Milestone).where(
                Milestone.mission_id == mission_id, Milestone.key == "m2-backend"
            )
        )
        assert milestone is not None
        for round_, verdict, findings in (
            (
                1,
                "fail",
                [{"severity": "major", "message": "a"}, {"severity": "minor", "message": "b"}],
            ),
            (2, "pass", []),
        ):
            session.add(
                ValidatorReportRow(
                    mission_id=mission_id,
                    milestone_id=milestone.id,
                    validator="code-reviewer",
                    round=round_,
                    verdict=verdict,
                    data={"findings": findings, "commands": []},
                )
            )
        session.add(
            Need(
                mission_id=mission_id,
                kind="milestone_failed",
                summary="s",
                evidence={"milestone_id": "m2-backend"},
                status="answered",
                answer={"action": "accept"},
                created_at=at(10),
                answered_at=at(20),
            )
        )

    report = await report_of(app, mission_id)

    m2 = next(m for m in report.milestones if m.key == "m2-backend")
    assert m2.rounds == 2 and m2.validators == ["code-reviewer", "security"]
    assert [(r.round, r.verdict, r.findings, r.blocking) for r in m2.reports] == [
        (1, "fail", 2, 1),
        (2, "pass", 0, 0),
    ]
    assert m2.answers == ["milestone_failed: accept"]
    m1 = next(m for m in report.milestones if m.key == "m1-foundation")
    assert m1.rounds == 0 and m1.reports == []


async def test_process_counts_only_what_was_recorded(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    await emit(
        app,
        mission_id,
        [
            (
                1,
                EventType.ESCALATED,
                None,
                {
                    "persona": "backend",
                    "feature_id": "f",
                    "attempt": 3,
                    "connection": "c",
                    "model": "m",
                    "reason": "r",
                },
            ),
            (
                2,
                EventType.PROVIDER_FALLBACK,
                None,
                {"from_provider": "a", "to_provider": "b", "reason": "r"},
            ),
            (
                3,
                EventType.PROVIDER_FALLBACK,
                None,
                {"from_provider": "a", "to_provider": "b", "reason": "r"},
            ),
            (
                4,
                EventType.KEY_ROTATED,
                None,
                {"connection": "c", "from_key": "k1", "to_key": "k2", "reason": "r"},
            ),
            (
                5,
                EventType.GUARDRAIL_TRIGGERED,
                None,
                {"guardrail": "prompt_injection", "action": "warned", "reason": "r"},
            ),
            (
                6,
                EventType.BUDGET_WARNING,
                None,
                {"scope": "mission", "spent_usd": 0.8, "budget_usd": 1.0, "percent": 80},
            ),
            (
                7,
                EventType.ATTEMPT_REJECTED,
                None,
                {
                    "feature_id": "f",
                    "attempt": 1,
                    "detail": "provider outage",
                    "feedback": "x",
                    "counted": False,
                },
            ),
        ],
    )

    process = (await report_of(app, mission_id)).process

    assert (process.escalations, process.provider_fallbacks, process.key_rotations) == (1, 2, 1)
    assert process.guardrail_triggers == 1 and process.budget_warnings == ["mission at 80%"]
    assert (process.rejected_attempts, process.provider_outages) == (0, 1)


async def test_an_unknown_mission_has_no_report(app: FastAPI) -> None:
    with pytest.raises(ReportNotFound):
        async with app.state.sessionmaker() as session:
            await build_report(session, uuid.uuid4())


def test_durations_read_as_hours_minutes_seconds() -> None:
    assert fmt_duration(3723) == "1h 02m 03s"
    assert fmt_duration(123) == "2m 03s"
    assert fmt_duration(9) == "9s"
    assert fmt_duration(None) == "unknown"


# ---------- the changes ----------


async def test_changes_come_from_git_when_the_worktree_exists(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    run_id = await run_of(app, mission_id)
    async with app.state.sessionmaker() as session:
        run = await session.get(Run, run_id)
    worktree = Path(run.worktree_path or "")
    (worktree / "src").mkdir()
    (worktree / "src" / "a.js").write_text("1\n")
    git_output(worktree, "add", "-A")
    git_output(worktree, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "work")

    changes = (await report_of(app, mission_id)).changes

    assert changes.source.startswith("git diff")
    assert [(f.path, f.change_type) for f in changes.files] == [("src/a.js", "added")]
    assert changes.mission_files_hidden >= 1  # the .hex/ mission files, not listed
    assert changes.apply_state is None


# ---------- the routes ----------


async def test_the_report_routes(app: FastAPI, client: httpx.AsyncClient, repo: Path) -> None:
    mission_id = await seed_mission(app, client, repo)
    await add_calls(app, mission_id, [{"est_cost_usd": Decimal("0.25"), "input_tokens": 9}])

    response = await client.get(f"/api/missions/{mission_id}/report")

    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["mission_id"] == str(mission_id)
    assert body["totals"]["cost_usd"] == "0.25"  # a decimal string, never a float
    assert body["models"][0]["cost_usd"] == "0.25"
    assert body["summary"]["wall_s"] == 3600

    markdown = await client.get(f"/api/missions/{mission_id}/report.md")

    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    short = str(mission_id).replace("-", "")[:8]
    assert (
        markdown.headers["content-disposition"] == f'attachment; filename="hex-report-{short}.md"'
    )
    assert markdown.text.startswith("# Mission report: Todo app")
    assert "$0.25" in markdown.text and "1h 00m 00s" in markdown.text


async def test_a_tiny_cost_is_written_out_in_full(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    await add_calls(app, mission_id, [{"est_cost_usd": Decimal("0.0000001"), "input_tokens": 1}])

    body = (await client.get(f"/api/missions/{mission_id}/report")).json()

    assert body["totals"]["cost_usd"] == "0.0000001"  # not "1E-7"


async def test_the_report_routes_404_for_an_unknown_mission_and_need_the_token(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    missing = uuid.uuid4()
    for suffix in ("report", "report.md"):
        assert (await client.get(f"/api/missions/{missing}/{suffix}")).status_code == 404
    client.headers.pop("Authorization")
    assert (await client.get(f"/api/missions/{missing}/report")).status_code == 401


async def test_health_reports_uptime(client: httpx.AsyncClient) -> None:
    body = (await client.get("/api/health")).json()

    assert body["uptime_s"] >= 0
    started = datetime.fromisoformat(body["started_at"].replace("Z", "+00:00"))
    assert started <= datetime.now(UTC)


# ---------- the new llm_calls columns ----------


def _request() -> LLMRequest:
    return LLMRequest(purpose="coder", messages=[ChatMessage(role="user", content="hi")])


def _anthropic(usage: dict[str, int]) -> AnthropicAdapter:
    return AnthropicAdapter(
        api_key="sk-ant-secret-0123456789",
        model="claude-sonnet-5-5",
        pricing=Pricing({}),
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200, json={"content": [{"type": "text", "text": "ok"}], "usage": usage}
            )
        ),
    )


def _compat(usage: dict[str, Any]) -> OpenAICompatAdapter:
    return OpenAICompatAdapter(
        name="groq",
        base_url="https://api.example.test/v1",
        api_key="k",
        model="m",
        pricing=Pricing({}),
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200, json={"choices": [{"message": {"content": "ok"}}], "usage": usage}
            )
        ),
    )


async def test_anthropic_reports_cached_input_tokens_or_null() -> None:
    cached = await _anthropic(
        {"input_tokens": 10, "cache_read_input_tokens": 90, "output_tokens": 5}
    ).complete(_request())
    assert (cached.input_tokens, cached.cached_input_tokens) == (100, 90)  # cached is part of input

    none_reported = await _anthropic({"input_tokens": 10, "output_tokens": 5}).complete(_request())
    assert none_reported.cached_input_tokens is None  # unknown, not 0


async def test_openai_compatible_reports_cached_tokens_or_null() -> None:
    cached = await _compat(
        {
            "prompt_tokens": 100,
            "completion_tokens": 5,
            "prompt_tokens_details": {"cached_tokens": 64},
        }
    ).complete(_request())
    assert (cached.input_tokens, cached.cached_input_tokens) == (100, 64)

    absent = await _compat({"prompt_tokens": 100, "completion_tokens": 5}).complete(_request())
    assert absent.cached_input_tokens is None
    no_details = await _compat(
        {"prompt_tokens": 1, "completion_tokens": 1, "prompt_tokens_details": None}
    ).complete(_request())
    assert no_details.cached_input_tokens is None


async def test_the_router_stores_the_agent_and_cached_tokens(app: FastAPI) -> None:
    from app.events.log import EventType as _E  # noqa: F401
    from app.providers.router import CallContext, ProviderRouter

    run_id = uuid.uuid4()
    async with app.state.sessionmaker.begin() as session:
        from app.db.models import Project

        project = Project(name="p", workspace_path="/tmp/p")
        session.add(project)
        await session.flush()
        session.add(Run(id=run_id, project_id=project.id, title="t"))
    router = ProviderRouter(
        [
            ScriptedAdapter(
                lambda r: Completion(
                    content="ok", input_tokens=100, output_tokens=5, cached_input_tokens=64
                )
            )
        ],
        app.state.sessionmaker,
    )

    result = await router.complete(_request(), CallContext(run_id=run_id, agent_id="backend_01"))

    assert result.ok and result.cached_input_tokens == 64
    async with app.state.sessionmaker() as session:
        [row] = list(await session.scalars(select(LLMCall).where(LLMCall.run_id == run_id)))
    assert (row.agent_id, row.cached_input_tokens, row.input_tokens) == ("backend_01", 64, 100)
    # A call made without an agent keeps null, not an invented name.
    other = await router.complete(_request(), CallContext(run_id=run_id))
    assert other.ok
    async with app.state.sessionmaker() as session:
        rows = list(await session.scalars(select(LLMCall.agent_id).where(LLMCall.run_id == run_id)))
    assert sorted(r or "" for r in rows) == ["", "backend_01"]


# ---------- apply with the report ----------


async def completed_with_changes(app: FastAPI, client: httpx.AsyncClient, repo: Path) -> uuid.UUID:
    mission_id = await seed_mission(app, client, repo)
    run_id = await run_of(app, mission_id)
    async with app.state.sessionmaker() as session:
        run = await session.get(Run, run_id)
    worktree = Path(run.worktree_path or "")
    (worktree / "src").mkdir()
    (worktree / "src" / "a.js").write_text("module.exports = 1\n")
    git_output(worktree, "add", "-A")
    git_output(worktree, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "work")
    return mission_id


async def test_apply_adds_the_report_in_the_same_commit_when_asked(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await completed_with_changes(app, client, repo)

    response = await client.post(
        f"/api/missions/{mission_id}/apply",
        json={"add_report": True, "include_mission_files": False},
    )

    assert response.status_code == 200, response.text
    commit = response.json()["apply"]["commit"]
    committed = set(git_output(repo, "show", "--name-only", "--format=", commit).split())
    assert committed == {"src/a.js", "HEX-REPORT.md"}
    report = (repo / "HEX-REPORT.md").read_text()
    assert report.startswith("# Mission report: Todo app")
    assert "src/a.js" in report  # the changes section names the mission's files
    assert "HEX-REPORT.md" in response.json()["apply"]["files"]

    # Revert takes the report away with the rest.
    reverted = await client.post(f"/api/missions/{mission_id}/revert")
    assert reverted.status_code == 200, reverted.text
    assert not (repo / "HEX-REPORT.md").exists() and not (repo / "src" / "a.js").exists()


async def test_apply_without_the_option_writes_no_report(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await completed_with_changes(app, client, repo)

    response = await client.post(
        f"/api/missions/{mission_id}/apply", json={"include_mission_files": False}
    )

    assert response.status_code == 200, response.text
    commit = response.json()["apply"]["commit"]
    assert set(git_output(repo, "show", "--name-only", "--format=", commit).split()) == {"src/a.js"}
    assert not (repo / "HEX-REPORT.md").exists()


async def test_the_report_alone_is_not_a_reason_to_apply(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)  # the mission changed nothing

    response = await client.post(
        f"/api/missions/{mission_id}/apply",
        json={"add_report": True, "include_mission_files": False},
    )

    assert response.status_code == 409
    assert not (repo / "HEX-REPORT.md").exists()


# ---------- a real mission, and the reasons for rejection ----------

needs_docker = pytest.mark.skipif(not docker_available()[0], reason="Docker unavailable")


@needs_docker
async def test_the_report_of_a_real_mission_has_its_agents_checks_and_totals(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    from tests.conftest import use_adapter
    from tests.test_mission_runner import Script, approve, finish, new_mission

    use_adapter(app, ScriptedAdapter(Script()))
    mission = await new_mission(client, repo)
    await approve(client, mission)
    await finish(app)

    report = (await client.get(f"/api/missions/{mission['id']}/report")).json()

    assert report["summary"]["started_at_source"] == "recorded"
    assert report["summary"]["wall_s"] is not None and report["summary"]["wall_s"] >= 0
    agents = {a["agent"]: a for a in report["agents"]}
    assert {"backend_01", "frontend_01"} <= set(agents)
    assert not {"attempt", "gate", "decide", "mission", "prepare", "validate"} & set(agents)
    backend = agents["backend_01"]
    assert backend["source"] == "agent" and backend["persona"] == "backend"
    assert backend["time_s"] is not None and backend["calls"] >= 2
    assert backend["files_changed"] == ["src/todos.js", "src/todos.test.js"]  # from git
    assert backend["tools"].get("write_file") == 2
    features = {f["key"]: f for f in report["features"]}
    assert features["todo-model"]["outcome"] == "done"
    assert [c["name"] for c in features["todo-model"]["checks"]] == ["test"]
    assert features["todo-model"]["checks"][0]["exit_code"] == 0
    assert features["todo-model"]["elapsed_s"] is not None
    # The scripted provider reports no tokens and no price: the report says so.
    assert report["totals"]["tokens_in"] is None
    assert report["totals"]["unpriced_calls"] == report["totals"]["calls"]
    assert report["changes"]["source"].startswith("git diff")
    assert {f["path"] for f in report["changes"]["files"]} == {
        "src/filter.js",
        "src/filter.test.js",
        "src/todos.js",
        "src/todos.test.js",
    }
    markdown = (await client.get(f"/api/missions/{mission['id']}/report.md")).text
    assert "backend_01" in markdown and "| Cost | unknown |" in markdown


@needs_docker
async def test_an_invalid_report_from_the_agent_is_recorded_as_the_reason(
    app: FastAPI, client: httpx.AsyncClient, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.events.log import list_events
    from app.missions import runner as runner_module
    from tests.test_mission_runner import approve, finish, load, new_mission

    async def nonsense(*args: Any, **kwargs: Any) -> str:
        return "not a report"

    monkeypatch.setattr(runner_module, "run_worker", nonsense)
    mission = await new_mission(client, repo)
    await approve(client, mission)
    await finish(app)

    _, _, run = await load(app, mission["id"])
    async with app.state.sessionmaker() as session:
        events = await list_events(session, run.id)
    rejected = [e.payload for e in events if e.type == "attempt_rejected"]
    assert [(r["attempt"], r["detail"], r["counted"]) for r in rejected] == [
        (1, "invalid report", True),
        (2, "invalid report", True),
        (3, "invalid report", True),
    ]
    assert all(r["feedback"].startswith("Your report was not valid") for r in rejected)
    report = (await client.get(f"/api/missions/{mission['id']}/report")).json()
    feature = next(f for f in report["features"] if f["key"] == "todo-model")
    assert [r["detail"] for r in feature["rejected"]] == ["invalid report"] * 3
    assert report["process"]["rejected_attempts"] == 3


async def test_started_at_is_written_once(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    from app.missions.runner import MissionRunner

    mission_id = await seed_mission(
        app, client, repo, status="running", started=None, finished=None
    )
    runner = MissionRunner(app.state.services, mission_id)

    await runner._mark_started()
    async with app.state.sessionmaker() as session:
        first = (await session.get(Mission, mission_id)).started_at  # type: ignore[union-attr]
    assert first is not None

    await runner._mark_started()  # a resume keeps the first time
    async with app.state.sessionmaker() as session:
        second = (await session.get(Mission, mission_id)).started_at  # type: ignore[union-attr]
    assert second == first


async def test_the_report_message_is_posted_without_totals_when_the_report_fails(
    app: FastAPI, client: httpx.AsyncClient, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.db.models import Message
    from app.missions import chat_updates
    from app.reports import mission_report

    mission_id = await seed_mission(app, client, repo)

    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("no report today")

    await chat_updates.post_report_ready(app.state.services, mission_id)
    monkeypatch.setattr(mission_report, "build_report", broken)
    await chat_updates.post_report_ready(app.state.services, mission_id)

    async with app.state.sessionmaker() as session:
        texts = list(
            await session.scalars(
                select(Message.content)
                .where(Message.meta["report"].as_boolean())
                .order_by(Message.created_at)
            )
        )
    assert len(texts) == 2
    assert texts[0].startswith(
        "Report ready: wall time 1h 00m 00s, active time 1h 00m 00s; 0 of 3 features done; "
        "0 model calls"
    )
    assert texts[1] == "Report ready: open the Report tab for the details."


async def test_the_json_of_a_report_round_trips(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    mission_id = await seed_mission(app, client, repo)
    body = (await client.get(f"/api/missions/{mission_id}/report")).json()
    json.dumps(body)  # plain JSON
    assert set(body) == {
        "generated_at",
        "summary",
        "totals",
        "agents",
        "features",
        "milestones",
        "models",
        "process",
        "changes",
    }
