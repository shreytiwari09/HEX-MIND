"""Run one worker agent for a job (D89): the planner and coder of the chat run's workflow, or any
persona working on a feature (or QA writing acceptance tests).

The agent is a LangGraph tool loop (`worker_graph`) in this process. It calls models through
`HexChatModel` -> `ProviderRouter` and works on the run's worktree through the MCP workspace
server (one per job, a subprocess), plus the persona's plugins in feature mode. Only worktrees the
backend created are accepted. Every tool result the injection guardrail labelled becomes a
`guardrail_triggered` event; every tool call a `tool_called` event.
"""

import logging
from pathlib import Path
from typing import Any

from fastapi.concurrency import run_in_threadpool
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import BaseTool

from app.agents import roles
from app.agents.build import feature_prompt, system_prompt, tool_names_for
from app.agents.chat_model import HexChatModel, ProviderCallFailed
from app.agents.mcp_bridge import McpWorkspace
from app.agents.persona import Persona, UnknownPersona, get_persona
from app.agents.requests import PersonaRequest, WorkerRequest, WorkerRole
from app.agents.tools import CODER, READ_ONLY, make_tools, tool_summary
from app.agents.worker_graph import build_worker_graph, final_text
from app.context.preload import preload_files
from app.context.project_notes import (
    join_notes,
    project_instructions,
    project_memory_for_run,
)
from app.context.repo_map import build_repo_map
from app.events.log import EventType
from app.guardrails.injection import MARK, signals_of
from app.missions.models import AgentReport, MissionContext
from app.orchestration.graph import run_graph
from app.orchestration.services import Services
from app.plugins.runtime import PluginHost
from app.providers.assignments import route_for
from app.providers.base import Purpose
from app.providers.router import CallContext
from app.sandbox.contract import CONTRACT_PATH, DOCKERFILE_PATH
from app.skills.registry import Skill, SkillRegistry, skill_index
from app.telemetry.hub import TelemetryHub
from app.workspace.paths import ACCEPTANCE_DIR

logger = logging.getLogger(__name__)

# The chat run's agents are offered the house coding standards the way persona workers are
# offered their skills: an index in the prompt, the text through `load_skill`.
RUN_SKILLS = ["coding-standards"]


class WorkerFailed(RuntimeError):
    """A worker could not do its job. `cause` is the exception behind it (a `ProviderCallFailed`
    when every provider failed, which is an outage and not the agent's fault)."""

    def __init__(self, message: str, cause: BaseException | None = None) -> None:
        super().__init__(message)
        self.cause = cause

    @property
    def provider_outage(self) -> bool:
        return isinstance(self.cause, ProviderCallFailed)


async def run_worker(
    services: Services,
    hub: TelemetryHub,
    role: WorkerRole,
    request: WorkerRequest,
    *,
    prompt: str,
    parent: str,
) -> str:
    """Run the agent and return its final answer: the raw text for the planner and coder, a valid
    `AgentReport` as JSON for a persona. Raises `WorkerFailed`. In run events the agent is named
    `request.agent_id`, under `parent`."""
    try:
        return await _run(services, hub, role, request, prompt, parent)
    except Exception as exc:
        logger.warning("worker %s failed for run %s: %s", request.agent_id, request.run_id, exc)
        raise WorkerFailed(f"{type(exc).__name__}: {exc}"[:500], cause=exc) from exc


async def _run(
    services: Services,
    hub: TelemetryHub,
    role: WorkerRole,
    request: WorkerRequest,
    prompt: str,
    parent: str,
) -> str:
    settings = services.settings
    worktree = _checked_worktree(Path(request.worktree), settings.data_dir)
    persona = _persona_for(request) if isinstance(request, PersonaRequest) else None
    registry = SkillRegistry(settings.data_dir / "skills")
    offered = _offered_skills(registry, request, persona)
    mcp = McpWorkspace(
        root=worktree,
        workspace=Path(request.workspace),
        allowed_images=settings.sandbox_images,
        check_timeout_s=settings.sandbox_timeout_s,
        writable=_writable_for(request),
        write_only=_write_only_for(request),
        skills=tuple(s.name for s in offered),
        skills_dir=registry.user_dir,
        coordination=request.coordination if isinstance(request, PersonaRequest) else "blackboard",
    )
    await run_in_threadpool(mcp.start)
    plugin_host: PluginHost | None = None
    try:
        model = HexChatModel(
            router=services.providers,
            ctx=CallContext(
                run_id=request.run_id,
                task_id=request.task_id,
                agent_id=request.agent_id,
                complexity=request.complexity,
                route=await _route(services, persona, getattr(request, "escalate", False)),
                persona_id=persona.id if persona else None,
                variant_id=getattr(request, "variant_id", None),
            ),
            purpose=_purpose(role, request, persona),
        )

        def listener(name: str, args: dict[str, Any], ok: bool, text: str) -> None:
            _note_injection(hub, request, name, text)
            hub.record_threadsafe(
                EventType.TOOL_CALLED,
                task_id=request.task_id,
                agent_id=request.agent_id,
                tool=name,
                ok=ok,
                summary=_with_owner(
                    plugin_host.owner_of(name) if plugin_host else None,
                    tool_summary(name, args, text),
                ),
            )

        tools: list[BaseTool]
        if persona is not None:
            assert isinstance(request, PersonaRequest)
            ctx = MissionContext(
                worktree=worktree,
                workspace=Path(request.workspace),
                earlier_handoffs=request.earlier_handoffs,
            )
            # Plugins the orchestrator found ready for this persona. They run in the sandbox
            # (or are reached over https), never on the host, and never for acceptance tests.
            plugin_tools: list[BaseTool] = []
            if request.plugins and request.mode == "feature":
                plugin_host = PluginHost(request.plugins, worktree=worktree, listener=listener)
                plugin_tools = list(await run_in_threadpool(plugin_host.start))
            tools = [
                *make_tools(
                    mcp,
                    tool_names_for(
                        persona,
                        acceptance=request.mode == "acceptance",
                        coordination=request.coordination,
                    ),
                    listener,
                ),
                *plugin_tools,
            ]
            system = system_prompt(persona, request.feature)
            focus = [
                *request.feature.target_files,
                *(f for h in ctx.earlier_handoffs for f in h.files_changed),
            ]
            task = feature_prompt(
                persona,
                request.feature,
                ctx,
                request.feedback,
                acceptance=request.mode == "acceptance",
                skills=offered,
                plugin_tools=[t.name for t in plugin_tools],
                criteria=request.criteria,
                instructions=join_notes(
                    await run_in_threadpool(project_instructions, ctx.worktree),
                    await project_memory_for_run(services.sessionmaker, request.run_id),
                ),
                repo_map=await run_in_threadpool(build_repo_map, ctx.worktree, focus),
                # Builders get their target files up front. Not QA's acceptance tests (they
                # must not be written from the implementation) and not validators.
                files_text=(
                    await run_in_threadpool(preload_files, ctx.worktree, focus)
                    if persona.kind == "worker" and request.mode == "feature"
                    else ""
                ),
            )
        else:
            tools = make_tools(mcp, READ_ONLY if role == "planner" else CODER, listener)
            system = roles.PLANNER_SYSTEM if role == "planner" else roles.CODER_SYSTEM
            task = prompt
            if offered:
                task += (
                    "\n\nSkills you can load with load_skill(name) when one applies (do not load "
                    "them all):\n" + skill_index(offered)
                )
            task += f"\n\nExpected final answer: {request.expected_output}"

        max_iterations = settings.agent_max_iterations
        graph = build_worker_graph(
            model, tools, max_iterations=max_iterations, name=request.agent_id
        )
        state = await run_graph(
            graph,
            {
                "messages": [SystemMessage(system), HumanMessage(task)],
                "iterations": 0,
                "final_now": False,
            },
            telemetry=hub,
            task_id=request.task_id,
            parent=parent,
            kind="agent",
            recursion_limit=2 * max_iterations + 6,
        )
        raw = final_text(state["messages"])
        if persona is None:
            return raw
        # A worker's answer must be a valid report; anything else fails the task so the
        # orchestrator's escalation ladder can react.
        return roles.parse_json_output(raw, AgentReport).model_dump_json()
    finally:
        if plugin_host is not None:
            await run_in_threadpool(plugin_host.close)
        await run_in_threadpool(mcp.close)


async def _route(services: Services, persona: Persona | None, escalate: bool) -> Any:
    """The persona's assigned models, or None to use the global provider order."""
    if persona is None:
        return None
    async with services.sessionmaker() as session:
        return await route_for(session, persona.id, escalate=escalate)


def _purpose(role: WorkerRole, request: WorkerRequest, persona: Persona | None) -> Purpose:
    # Writing tests is coding work, whatever the persona's usual role.
    if isinstance(request, PersonaRequest) and request.mode == "acceptance":
        return "coder"
    if persona is not None:
        return persona.purpose
    return "planner" if role == "planner" else "coder"


def _note_injection(hub: TelemetryHub, request: WorkerRequest, tool: str, text: str) -> None:
    """A tool result the injection guardrail labelled becomes a `guardrail_triggered` event."""
    signals = _marked_source(text)
    if signals is None:
        return
    hub.record_threadsafe(
        EventType.GUARDRAIL_TRIGGERED,
        task_id=request.task_id,
        agent_id=request.agent_id,
        guardrail="prompt_injection",
        action="warned",
        reason=f"{tool}: {signals}"[:300],
    )


def _writable_for(request: WorkerRequest) -> tuple[str, ...]:
    """Files an agent may write inside the read-only `.hex/` area: the DevOps persona writes the
    run contract and its Dockerfile (PRD §9.6), nobody else writes anything there."""
    if isinstance(request, PersonaRequest) and request.persona_id == "devops":
        return (CONTRACT_PATH, DOCKERFILE_PATH)
    return ()


def _write_only_for(request: WorkerRequest) -> tuple[str, ...]:
    """QA writing acceptance tests may write nothing but `tests/acceptance/`."""
    if isinstance(request, PersonaRequest) and request.mode == "acceptance":
        return (ACCEPTANCE_DIR,)
    return ()


def _marked_source(text: str) -> str | None:
    """If a tool's result was labelled by the injection guardrail, why (else None). The label may
    sit after the plugin wrapper line, so the start of the text is searched."""
    index = text[:400].find(MARK)
    return signals_of(text[index:]) if index >= 0 else None


def _with_owner(plugin_id: str | None, summary: str) -> str:
    """A plugin tool's call is logged as `[plugin-id] ...`, so the log says whose code ran."""
    return f"[{plugin_id}] {summary}" if plugin_id else summary


def _persona_for(request: PersonaRequest) -> Persona:
    """The persona a job runs as: the snapshot the orchestrator sent (it may be edited or
    custom), else the built-in one. Raises UnknownPersona."""
    if request.persona is not None:
        if request.persona.id != request.persona_id:
            raise UnknownPersona(request.persona_id)
        return request.persona
    return get_persona(request.persona_id)


def _offered_skills(
    registry: SkillRegistry, request: WorkerRequest, persona: Persona | None
) -> list[Skill]:
    """The skills an agent is offered: a persona's own plus the feature's extras, the coding
    standards for the chat run's planner and coder; only those that exist and are valid."""
    if isinstance(request, PersonaRequest):
        if persona is None:
            return []
        names = [*persona.skills, *request.feature.extra_skills]
    else:
        names = RUN_SKILLS
    found, _ = registry.resolve(names)
    return found


def _checked_worktree(path: Path, data_dir: Path) -> Path:
    """Agents may only work in run worktrees the backend created."""
    root = (data_dir / "worktrees").resolve()
    resolved = path.resolve()
    if not resolved.is_relative_to(root) or not resolved.is_dir():
        raise PermissionError(f"not a run worktree: {path}")
    return resolved
