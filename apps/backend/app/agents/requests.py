"""What the orchestrator asks a worker agent to do (D89: the worker runs in the same process, so
this is a plain request object, no wire format).

`planner` and `coder` are the fixed roles of the chat run's workflow. `persona` serves any
persona (PRD §12.3): the request names the persona and the feature, and `execute.run_worker`
builds the agent.
"""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.build import REPORT_EXPECTED
from app.agents.persona import Persona
from app.missions.models import Coordination, Feature, Handoff
from app.plugins.config import PluginSpec

WorkerRole = Literal["planner", "coder", "persona"]


class WorkerRequest(BaseModel):
    run_id: uuid.UUID
    task_id: uuid.UUID | None = None
    # The agent's name in run events and tool calls (planner, coder_01, backend_01, ...).
    agent_id: str
    worktree: str
    workspace: str
    complexity: str | None = None
    expected_output: str


class PersonaRequest(WorkerRequest):
    """A request to the `persona` role: which persona does which feature, and what came before."""

    persona_id: str
    # The persona as the orchestrator has it now (the user may have edited it or made it).
    # Without it the built-in persona is used.
    persona: Persona | None = None
    # The plugins that are ready for this persona now (enabled, and approved if risky), with
    # their configuration: only these are ever started.
    plugins: list[PluginSpec] = Field(default_factory=list)
    # The prompt variant the mission runs under (already applied to `persona`); recorded on every
    # model call of this job.
    variant_id: str | None = None
    # How the mission shares state (PRD §9.8). With "messaging" the worker has no mission board:
    # this request is everything it learns about the mission, so the feature's validation
    # criteria travel in it too.
    coordination: Coordination = "blackboard"
    criteria: list[str] = Field(default_factory=list)
    feature: Feature
    earlier_handoffs: list[Handoff] = Field(default_factory=list)
    # The exact findings of a rejected attempt, for the retry (PRD §8.6).
    feedback: str | None = None
    # The last attempt runs on the persona's escalation model, if it has one (PRD §8.6, §10.5).
    escalate: bool = False
    # "acceptance": QA writes acceptance tests (PRD §8.5), confined to tests/acceptance/.
    mode: Literal["feature", "acceptance"] = "feature"
    expected_output: str = REPORT_EXPECTED
