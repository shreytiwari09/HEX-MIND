"""A mission as LangGraph graphs: their shape, the way they pause, retry and escalate, and the
events they leave. Missions run for real (see test_mission_runner); only the models are scripted."""

import asyncio
import uuid
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langgraph.errors import GraphRecursionError

from app.db.models import Mission
from app.events.log import list_events
from app.missions import graph as mission_graph_module
from app.missions import service
from app.missions.graph import build_feature_graph, mission_graph
from app.missions.runner import (
    FEATURE_STEP_LIMIT,
    MAX_ATTEMPTS,
    Attempt,
    MissionRunner,
    mission_step_limit,
)
from app.providers.base import Completion
from app.sandbox.runner import docker_available
from tests.conftest import ScriptedAdapter, use_adapter
from tests.test_mission_runner import (
    GOOD,
    GatedAdapter,
    Script,
    approve,
    finish,
    load,
    needs,
    new_mission,
)

needs_docker = pytest.mark.skipif(not docker_available()[0], reason="Docker unavailable")

# The mission's own nodes; every other agent in a mission's events is a worker or a validator.
MISSION_NODES = {
    "mission", "prepare", "next_milestone", "acceptance_tests", "features", "build_feature",
    "validate", "finish", "gate", "attempt", "decide",
}  # fmt: skip


def edges_of(graph: Any) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in graph.get_graph().edges}


def test_the_mission_graph_has_one_node_per_step_of_the_plan() -> None:
    graph = mission_graph(SimpleNamespace())  # type: ignore[arg-type]

    nodes = set(graph.get_graph().nodes)
    assert nodes == {
        "__start__", "prepare", "next_milestone", "acceptance_tests", "features",
        "build_feature", "validate", "finish", "__end__",
    }  # fmt: skip
    assert edges_of(graph) == {
        ("__start__", "prepare"),
        ("prepare", "next_milestone"),
        ("prepare", "finish"),
        ("next_milestone", "acceptance_tests"),
        ("next_milestone", "validate"),
        ("next_milestone", "finish"),
        ("acceptance_tests", "features"),
        ("acceptance_tests", "finish"),
        ("features", "build_feature"),
        ("features", "validate"),
        ("features", "finish"),
        ("build_feature", "features"),
        ("build_feature", "finish"),
        ("validate", "features"),
        ("validate", "next_milestone"),
        ("validate", "finish"),
        ("finish", "__end__"),
    }


def test_the_feature_subgraph_loops_gate_attempt_decide() -> None:
    graph = build_feature_graph(SimpleNamespace())  # type: ignore[arg-type]

    assert set(graph.get_graph().nodes) == {"__start__", "gate", "attempt", "decide", "__end__"}
    assert edges_of(graph) == {
        ("__start__", "gate"),
        ("gate", "attempt"),
        ("gate", "__end__"),
        ("attempt", "decide"),
        ("decide", "gate"),
        ("decide", "__end__"),
    }
    assert graph.name == "build_feature_graph"  # not the name of the node that runs it


async def run_of(app: FastAPI, mission_id: str) -> list[Any]:
    _, _, run = await load(app, mission_id)
    async with app.state.sessionmaker() as session:
        return list(await list_events(session, run.id))


def started(events: list[Any]) -> Counter[str]:
    return Counter(e.payload["agent"] for e in events if e.type == "agent_started")


@needs_docker
async def test_each_node_of_a_mission_is_one_agent_in_the_events(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    use_adapter(app, ScriptedAdapter(Script()))
    mission = await new_mission(client, repo)

    await approve(client, mission)
    await finish(app)

    events = await run_of(app, mission["id"])
    seen = started(events)
    # Two milestones of one feature each: no node is recorded twice for one visit.
    assert {name: seen[name] for name in MISSION_NODES} == {
        "mission": 1, "prepare": 1, "next_milestone": 3, "acceptance_tests": 2, "features": 4,
        "build_feature": 2, "validate": 2, "finish": 1, "gate": 2, "attempt": 2, "decide": 2,
    }  # fmt: skip
    finished = Counter(e.payload["agent"] for e in events if e.type == "agent_finished")
    assert finished == seen  # every agent that started also ended
    assert all(e.payload["ok"] for e in events if e.type == "agent_finished")
    # The nodes form a tree under the mission; the workers hang under the node that asked.
    parents = {e.payload["agent"]: e.payload["parent"] for e in events if e.type == "agent_started"}
    assert parents["mission"] is None and parents["prepare"] == "mission"
    assert parents["build_feature"] == "mission"
    assert parents["gate"] == parents["attempt"] == parents["decide"] == "build_feature"
    assert parents["backend_01"] == parents["frontend_01"] == "attempt"
    workers = {n for n in seen if n not in MISSION_NODES}
    assert workers == {"backend_01", "frontend_01"} and all(seen[n] == 1 for n in workers)


@needs_docker
async def test_a_paused_mission_stops_before_the_next_feature_and_resume_carries_on(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    script = Script()
    adapter = GatedAdapter(script, "Todo model")
    use_adapter(app, adapter)
    mission = await new_mission(client, repo)

    await approve(client, mission)
    await asyncio.wait_for(adapter.reached.wait(), timeout=60)
    await client.post(f"/api/missions/{mission['id']}/pause")
    adapter.gate.set()
    await finish(app)

    events = await run_of(app, mission["id"])
    seen = started(events)
    # The first feature's attempt finished; the graph went to `finish` instead of the next one.
    assert (seen["build_feature"], seen["attempt"], seen["finish"]) == (1, 1, 1)
    assert "frontend_01" not in seen and "Filter helper" not in script.prompts
    row, features, _ = await load(app, mission["id"])
    assert row.status == "paused" and features["filter-helper"].status == "pending"

    await client.post(f"/api/missions/{mission['id']}/resume")
    await finish(app)

    events = await run_of(app, mission["id"])
    seen = started(events)
    row, features, _ = await load(app, mission["id"])
    assert row.status == "completed"
    # Only the feature that was still open was built; the finished one was not touched again.
    assert (seen["build_feature"], seen["attempt"]) == (2, 2) and seen["prepare"] == 2
    assert seen["backend_01"] == seen["frontend_01"] == 1
    assert len(script.prompts["Todo model"]) == 1 and len(script.prompts["Filter helper"]) == 1
    assert [f.attempts for f in features.values()] == [1, 1]


@needs_docker
async def test_a_feature_is_retried_escalated_and_then_waits_for_the_user_in_the_subgraph(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    from tests.test_catalog import _connection, serve, service

    app.state.services.catalog = service(app.state.settings.data_dir, serve())
    openai = await _connection(app, "OpenAI", "openai", ["gpt-5-mini", "gpt-5"])
    await client.put(
        "/api/assignments/backend",
        json={
            "primary": {"connection_id": str(openai.id), "model": "gpt-5-mini"},
            "escalate": {"connection_id": str(openai.id), "model": "gpt-5"},
        },
    )
    script = Script({("Todo model", 0): [], ("Filter helper", 0): GOOD["Filter helper"]})
    use_adapter(app, ScriptedAdapter(script))
    mission = await new_mission(client, repo)

    await approve(client, mission)
    await finish(app)

    events = await run_of(app, mission["id"])
    seen = started(events)
    # One round of the loop per attempt, and a last gate that finds the attempts used up.
    assert (seen["gate"], seen["attempt"], seen["decide"]) == (MAX_ATTEMPTS + 1, MAX_ATTEMPTS, 3)
    assert seen["build_feature"] == 1 and seen["finish"] == 1
    assert [seen[f"backend_{n:02d}"] for n in (1, 2, 3)] == [1, 1, 1]
    # Only the last attempt is escalated, and that is written down once.
    [escalated] = [e for e in events if e.type == "escalated"]
    assert (escalated.payload["attempt"], escalated.payload["model"]) == (MAX_ATTEMPTS, "gpt-5")
    assert escalated.agent_id == f"backend_{MAX_ATTEMPTS:02d}"
    [need] = await needs(app, mission["id"])
    assert need.kind == "feature_failed" and need.evidence["attempts"] == MAX_ATTEMPTS
    row, features, _ = await load(app, mission["id"])
    assert row.status == "needs_user" and features["todo-model"].status == "failed"
    assert "frontend_01" not in seen  # the next feature never started


def feature_plan(milestones: int, per_milestone: int) -> dict[str, Any]:
    return {
        "title": "Big plan",
        "milestones": [
            {
                "id": f"m{m}",
                "title": f"Milestone {m}",
                "features": [
                    {
                        "id": f"f{m}-{f}",
                        "title": f"Feature {m}-{f}",
                        "persona": "backend",
                        "expected_behavior": ["it works"],
                    }
                    for f in range(per_milestone)
                ],
            }
            for m in range(milestones)
        ],
    }


@needs_docker
async def test_a_mission_of_many_steps_runs_past_langgraphs_default_limit(
    app: FastAPI, client: httpx.AsyncClient, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three milestones of four features take far more than 25 graph steps. The attempts are
    stubbed (a real worker per feature would only make the test slow); everything else is real."""
    use_adapter(app, ScriptedAdapter(lambda request: Completion(content="unused")))

    async def attempt(self: MissionRunner, key: str, number: int, feedback: str | None) -> Attempt:
        async with self.services.sessionmaker.begin() as session:
            row = await self._feature(session, key)
            mission = await session.get(Mission, self.mission_id)
            assert mission is not None
            row.status, row.attempts = "done", row.attempts + 1
            await service.set_feature(session, mission, row, "done")
        return Attempt("accepted")

    monkeypatch.setattr(MissionRunner, "attempt", attempt)
    mission = await new_mission(client, repo, feature_plan(3, 4))

    await approve(client, mission)
    await finish(app)

    row, features, _ = await load(app, mission["id"])
    assert row.status == "completed"
    assert {f.status for f in features.values()} == {"done"} and len(features) == 12
    events = await run_of(app, mission["id"])
    seen = started(events)
    steps = sum(seen[n] for n in MISSION_NODES - {"mission", "gate", "attempt", "decide"})
    assert steps > 25  # prepare, 4 x next_milestone, 3 x 11, finish: 39
    assert steps <= mission_step_limit(3, 12)
    assert "run_failed" not in {e.type for e in events}


async def test_without_a_limit_set_for_the_plan_the_same_mission_hits_the_default() -> None:
    """The reason `mission_step_limit` exists: LangGraph's own default stops this graph."""
    walked: list[str] = []

    class Runner(SimpleNamespace):
        async def prepare(self) -> list[str]:
            return [str(uuid.uuid4()) for _ in range(3)]

        async def running(self) -> bool:
            return True

        async def milestone_status(self, milestone_id: uuid.UUID) -> str:
            return "active"

        async def set_milestone(self, milestone_id: uuid.UUID, status: str) -> None:
            return None

        async def write_acceptance_tests(self, milestone_id: uuid.UUID) -> None:
            return None

        async def open_feature_keys(self, milestone_id: uuid.UUID) -> list[str]:
            return [f"f{n}" for n in range(4)]

        async def gate(self, key: str, feedback: str | None) -> int | None:
            return 1

        async def attempt(self, key: str, number: int, feedback: str | None) -> Attempt:
            walked.append(key)
            return Attempt("accepted")

        async def validate_round(self, milestone_id: uuid.UUID, round_no: int) -> Any:
            return "ok", []

        async def settle(self) -> None:
            return None

        async def complete(self) -> None:
            return None

    graph = mission_graph(Runner())  # type: ignore[arg-type]
    with pytest.raises(GraphRecursionError):
        await graph.ainvoke({}, config={"recursion_limit": 25})

    walked.clear()
    await graph.ainvoke({}, config={"recursion_limit": mission_step_limit(3, 12)})
    assert len(walked) == 12


def test_the_feature_subgraph_is_bounded_by_its_attempts() -> None:
    assert FEATURE_STEP_LIMIT > 3 * MAX_ATTEMPTS + 1  # gate, attempt, decide per attempt + a gate
    assert mission_graph_module.FEATURE_STEP_LIMIT == FEATURE_STEP_LIMIT
