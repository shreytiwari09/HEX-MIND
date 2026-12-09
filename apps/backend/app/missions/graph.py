"""A mission as LangGraph graphs (decisions D88 and D89). LangGraph owns the control flow; the
database stays the source of truth, so there is no checkpointer: a mission that was paused or
interrupted starts again from what the database says (done features are skipped).

The mission graph walks the plan::

    START -> prepare -> next_milestone --(none left)--> finish -> END
                          |      |
        (needs building)  |      +--(already built)--+
                          v                          |
                   acceptance_tests -> features <-> build_feature
                                          |
                                          v
              next_milestone <--(ok)-- validate --(findings: fix round)--> features

`features` hands out the milestone's pending features one at a time to `build_feature`, whose
body is a subgraph with the attempt loop for one feature::

    START -> gate --(go)--> attempt -> decide --(rejected)--> gate
               |                          |
               +--(stopped)--> END <------+--(done, stopped)

After every node an edge checks the mission is still running: paused, stopped or waiting in
"Needs you" go to `finish`, which exits the way a mission has always exited (`settle`; or
`complete` when every milestone passed). The node bodies are `MissionRunner`'s methods.
"""

import logging
import uuid
from collections.abc import Callable
from typing import Literal

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from typing_extensions import TypedDict

from app.missions import chat_updates, service
from app.missions.runner import (
    FEATURE_STEP_LIMIT,
    Attempt,
    FeatureJob,
    MissionAborted,
    MissionRunner,
)
from app.orchestration.graph import run_graph
from app.orchestration.run import _innermost
from app.orchestration.services import Services

logger = logging.getLogger(__name__)


class MissionState(TypedDict, total=False):
    """Where the mission is in its plan. Everything else is read from the database."""

    milestones: list[str]  # milestone ids, in plan order
    index: int  # how many of them have been looked at
    milestone_id: str  # the one being worked on
    build: bool  # it still has features to build (else it is validated as it stands)
    round: int  # its validation round, from 1
    queue: list[FeatureJob]  # features still to build in this pass
    current: FeatureJob | None  # the feature being built now
    verdict: Literal["ok", "fix"]  # what the last validation round decided
    stopped: bool  # paused, stopped, or waiting for the user: go to `finish`
    done: bool  # no milestone is left


class FeatureState(TypedDict, total=False):
    """One feature's attempts."""

    feature_key: str
    feedback: str | None  # the findings the next attempt must address
    attempt: int  # the number of the attempt about to run (or running)
    detail: str
    # "go" / "accepted" / "rejected" / "outage" while it works, then "done" or "stopped".
    outcome: str


# ---------- the feature subgraph ----------


def build_feature_graph(runner: MissionRunner) -> CompiledStateGraph:
    """The attempts at one feature: gate, attempt, decide, and back to the gate on a rejection.
    Ends with outcome "done" or "stopped" (paused, a budget spent, attempts out, or an outage:
    the last three leave the mission in "Needs you")."""

    async def gate(state: FeatureState) -> FeatureState:
        number = await runner.gate(state["feature_key"], state.get("feedback"))
        if number is None:
            return {"outcome": "stopped"}
        return {"outcome": "go", "attempt": number}

    async def attempt(state: FeatureState) -> FeatureState:
        # One try: the persona works, the facts come from git and the sandbox, and an accepted
        # feature is committed. The last attempt runs on the escalation model.
        result: Attempt = await runner.attempt(
            state["feature_key"], state["attempt"], state.get("feedback")
        )
        return {"outcome": result.outcome, "feedback": result.feedback, "detail": result.detail}

    async def decide(state: FeatureState) -> FeatureState:
        match state["outcome"]:
            case "accepted":
                return {"outcome": "done"}
            case "outage":  # not the agent's fault: no attempt is counted
                await runner.need_provider_outage(state["feature_key"], state.get("detail", ""))
                return {"outcome": "stopped"}
            case _:  # rejected: the gate decides whether another attempt is allowed
                return {}

    def after_gate(state: FeatureState) -> str:
        return "attempt" if state["outcome"] == "go" else END

    def after_decide(state: FeatureState) -> str:
        return "gate" if state["outcome"] == "rejected" else END

    graph = StateGraph(FeatureState)
    graph.add_node("gate", gate, metadata={"hex_kind": "step"})
    graph.add_node("attempt", attempt, metadata={"hex_kind": "step"})
    graph.add_node("decide", decide, metadata={"hex_kind": "step"})
    graph.add_edge(START, "gate")
    graph.add_conditional_edges("gate", after_gate, {"attempt": "attempt", END: END})
    graph.add_edge("attempt", "decide")
    graph.add_conditional_edges("decide", after_decide, {"gate": "gate", END: END})
    # Not named like the node that runs it: the telemetry shows nodes as agents, once each.
    return graph.compile(name="build_feature_graph")


# ---------- the mission graph ----------


def mission_graph(runner: MissionRunner) -> CompiledStateGraph:
    feature_graph = build_feature_graph(runner)

    async def prepare(_: MissionState) -> MissionState:
        return {"milestones": await runner.prepare(), "index": 0}

    async def next_milestone(state: MissionState) -> MissionState:
        """The next milestone that is not already passed or accepted. One that was built before
        (completed or failed) goes straight to validation, as a resumed mission always has."""
        ids, index = state["milestones"], state["index"]
        while index < len(ids):
            milestone_id = ids[index]
            index += 1
            status = await runner.milestone_status(uuid.UUID(milestone_id))
            if status in ("passed", "accepted"):
                continue
            return {
                "index": index,
                "milestone_id": milestone_id,
                "round": 1,
                "build": status not in ("completed", "failed"),  # else validate what is built
                "queue": [],
                "current": None,
                "done": False,
            }
        return {"index": index, "done": True}

    async def acceptance_tests(state: MissionState) -> MissionState:
        """Mark the milestone active, have QA write its acceptance tests, and line up the features
        still to build."""
        milestone_id = uuid.UUID(state["milestone_id"])
        await runner.set_milestone(milestone_id, "active")
        await runner.write_acceptance_tests(milestone_id)
        keys = await runner.open_feature_keys(milestone_id)
        return {"queue": [FeatureJob(key=k, feedback=None, fix=False) for k in keys]}

    async def features(state: MissionState) -> MissionState:
        """Take the next feature to build; none left ends this pass."""
        queue = list(state.get("queue", []))
        if not queue:
            return {"current": None}
        job = queue.pop(0)
        if job["fix"]:
            await runner.restart_feature(job["key"])
        return {"queue": queue, "current": job}

    async def build_feature(state: MissionState, config: RunnableConfig) -> MissionState:
        """Run the feature subgraph for the current feature. Its own state (a different schema)
        is mapped in and out here; it is given its own step limit."""
        job = state["current"]
        assert job is not None
        result = await feature_graph.ainvoke(
            {"feature_key": job["key"], "feedback": job["feedback"], "attempt": 0, "outcome": ""},
            config={**config, "recursion_limit": FEATURE_STEP_LIMIT},
        )
        return {} if result["outcome"] == "done" else {"stopped": True}

    async def validate(state: MissionState) -> MissionState:
        """One round of validation. A milestone that was just built is completed first."""
        milestone_id = uuid.UUID(state["milestone_id"])
        if await runner.milestone_status(milestone_id) == "active":
            await runner.set_milestone(milestone_id, "completed")
        verdict, jobs = await runner.validate_round(milestone_id, state["round"])
        if verdict == "stopped":
            return {"stopped": True}
        if verdict == "fix":
            return {"verdict": "fix", "queue": jobs, "round": state["round"] + 1}
        return {"verdict": "ok"}

    async def finish(state: MissionState) -> MissionState:
        # Stopped (or paused while the last step ran): leave it to the pause/stop that did it.
        if state.get("stopped") or not await runner.running():
            await runner.settle()
        else:
            await runner.complete()
        return {}

    def guard(source: str, then: Callable[[MissionState], str], targets: list[str]) -> None:
        """The edge after `source`: to `finish` when the mission is no longer running, otherwise
        to the node `then` picks from `targets`."""

        async def route(state: MissionState) -> str:
            if state.get("stopped") or not await runner.running():
                return "finish"
            return then(state)

        route.__name__ = f"after_{source}"  # the name LangGraph gives this edge's run
        graph.add_conditional_edges(source, route, [*targets, "finish"])

    graph = StateGraph(MissionState)
    for name, node in (
        ("prepare", prepare),
        ("next_milestone", next_milestone),
        ("acceptance_tests", acceptance_tests),
        ("features", features),
        ("build_feature", build_feature),
        ("validate", validate),
        ("finish", finish),
    ):
        graph.add_node(name, node, metadata={"hex_kind": "step"})
    graph.add_edge(START, "prepare")
    guard("prepare", lambda s: "next_milestone", ["next_milestone"])
    guard(
        "next_milestone",
        lambda s: "finish" if s["done"] else "acceptance_tests" if s["build"] else "validate",
        ["acceptance_tests", "validate"],
    )
    guard("acceptance_tests", lambda s: "features", ["features"])
    guard(
        "features",
        lambda s: "build_feature" if s["current"] else "validate",
        ["build_feature", "validate"],
    )
    guard("build_feature", lambda s: "features", ["features"])
    guard(
        "validate",
        lambda s: "features" if s["verdict"] == "fix" else "next_milestone",
        ["features", "next_milestone"],
    )
    graph.add_edge("finish", END)
    return graph.compile(name="mission")


async def execute_mission(services: Services, mission_id: uuid.UUID) -> None:
    """Run (or resume) a mission to its next stopping point. Unexpected failures mark the
    mission failed with a run_failed event."""
    runner = MissionRunner(services, mission_id)
    try:
        # Loaded before the graph runs: the telemetry hub the graph reports through is made here.
        await runner.load()
        assert runner.telemetry is not None
        await run_graph(
            mission_graph(runner),
            {},
            telemetry=runner.telemetry,
            recursion_limit=await runner.step_limit(),
        )
    except Exception as exc:
        exc = _innermost(exc)
        if not isinstance(exc, MissionAborted):
            logger.exception("mission %s failed", mission_id, exc_info=exc)
        if runner.telemetry is not None:
            await runner.fail(str(exc))
        else:
            async with services.sessionmaker.begin() as session:
                moved = await service.set_status(
                    session, mission_id, "failed", only_from=service.OPEN_STATES
                )
            if moved:
                await chat_updates.post_report_ready(services, mission_id)
    finally:
        await runner.close()
