"""Agent roles (plan §6). Planner and Coder are CrewAI agents, run as single-agent,
single-task crews from LangGraph nodes; the Reviewer is a structured model call in the run's
reflection loop (orchestration.run) whose schema and prompt live here. Outputs are JSON
validated with Pydantic; the agents' claims are never trusted for facts we can measure (changed
files come from git, check results from the sandbox)."""

import contextlib
import json
import re
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from crewai import Agent, Crew, Process, Task
from crewai.tools import BaseTool
from pydantic import BaseModel, Field, ValidationError

from app.agents.llm import HexLLM

if TYPE_CHECKING:
    from app.telemetry.hub import CrewCallbacks

T = TypeVar("T", bound=BaseModel)


# ---------- structured outputs ----------


class PlannedTask(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=3)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=8)
    target_files: list[str] = Field(default_factory=list, max_length=12)
    depends_on: list[int] = Field(default_factory=list, description="0-based indices of tasks")
    complexity: Literal["low", "medium", "high"] = "medium"


class Plan(BaseModel):
    tasks: list[PlannedTask] = Field(min_length=1, max_length=6)


class ReviewFinding(BaseModel):
    file: str | None = None
    line: int | None = None
    severity: Literal["info", "minor", "major", "critical"] = "minor"
    message: str


class ReviewResult(BaseModel):
    verdict: Literal["approved", "changes_requested", "blocked"]
    findings: list[ReviewFinding] = Field(default_factory=list)
    summary: str = ""


class OutputError(ValueError):
    pass


def parse_json_output(raw: str, model: type[T]) -> T:
    """Validate the first JSON object in an agent's final answer (fences and prose tolerated)."""
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else text[text.find("{") : text.rfind("}") + 1]
    if not candidate:
        raise OutputError("no JSON object found in the answer")
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise OutputError(str(exc)[:500]) from exc
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        unwrapped = _unwrap_schema_echo(data)
        if unwrapped is not None:
            with contextlib.suppress(ValidationError):
                return model.model_validate(unwrapped)
        raise OutputError(str(exc)[:500]) from exc


def _unwrap_schema_echo(data: Any) -> dict[str, Any] | None:
    """Some models copy the shape of the JSON schema they were shown and put their answer inside
    it: `{"title": "Implemented", "type": "array", "items": ["..."]}` for a list, or `{"value": x}`.
    Take the answer out of such fields; None when nothing looks like that."""
    if not isinstance(data, dict):
        return None
    changed = False
    out: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, dict) and isinstance(value.get("items"), list):
            out[key], changed = value["items"], True
        elif (
            isinstance(value, dict)
            and "value" in value
            and value.keys()
            <= {
                "value",
                "title",
                "type",
                "description",
            }
        ):
            out[key], changed = value["value"], True
        else:
            out[key] = value
    return out if changed else None


# ---------- agents ----------


def planner(llm: HexLLM, tools: list[BaseTool], max_iter: int) -> Agent:
    return Agent(
        role="Planner",
        goal="Break a software request into a few small, independent, testable tasks.",
        backstory=(
            "You are a senior engineer planning work for other agents. You inspect the current "
            "project files before planning, avoid duplicate or overlapping tasks, and never write "
            "code yourself."
        ),
        llm=llm, tools=tools, max_iter=max_iter, allow_delegation=False, verbose=False,
    )  # fmt: skip


def coder(llm: HexLLM, tools: list[BaseTool], max_iter: int) -> Agent:
    return Agent(
        role="Coder",
        goal="Implement one task with small, correct changes and passing tests.",
        backstory=(
            "You are a careful engineer. You read the current files before editing, follow the "
            "project's coding standards, make targeted edits, write tests for your change, and "
            "run the `test` check before finishing. You never claim results you did not observe."
        ),
        llm=llm, tools=tools, max_iter=max_iter, allow_delegation=False, verbose=False,
    )  # fmt: skip


async def run_agent(
    agent: Agent,
    description: str,
    expected_output: str,
    telemetry: "CrewCallbacks | None" = None,
) -> str:
    """Run a single-agent, single-task crew. `telemetry` wires CrewAI's step/task callbacks and
    before/after kickoff hooks to the TelemetryHub, inside a `crewai.crew` trace span."""
    task = Task(description=description, expected_output=expected_output, agent=agent)
    hooks: dict[str, Any] = {}
    if telemetry is not None:
        hooks = {
            "step_callback": telemetry.step_callback,
            "task_callback": telemetry.task_callback,
            "before_kickoff_callbacks": [telemetry.before_kickoff],
            "after_kickoff_callbacks": [telemetry.after_kickoff],
        }
    crew = Crew(
        agents=[agent],
        tasks=[task],
        process=Process.sequential,
        memory=False,
        verbose=False,
        **hooks,
    )
    with telemetry.span() if telemetry is not None else contextlib.nullcontext():
        try:
            result = await crew.kickoff_async()
        except Exception as exc:
            if telemetry is not None:
                telemetry.kickoff_failed(exc)
            raise
    return result.raw


# ---------- prompts ----------

PLAN_SCHEMA = json.dumps(Plan.model_json_schema()["$defs"]["PlannedTask"]["properties"])
REVIEW_SCHEMA = '{"verdict": "approved|changes_requested|blocked", "findings": [{"file": "...", "line": 1, "severity": "minor|major|critical", "message": "..."}], "summary": "..."}'  # noqa: E501


def _with_notes(instructions: str) -> str:
    """The project's instructions block (see `context.project_notes`) as a prompt section; empty
    when the project has none."""
    return f"\n{instructions}\n" if instructions else ""


def planner_prompt(request: str, instructions: str = "") -> str:
    return f"""Plan the implementation of this request for the project in the workspace:

{request}
{_with_notes(instructions)}
First inspect the project with the tools (list_files, read_file). Then produce 1 to 6 tasks.
Each task must be small enough for one engineer, list the files it will create or change in
target_files, and have concrete acceptance criteria that tests can check. Use depends_on
(0-based task indices) only when a task needs another's code. Tasks that change the same file
must depend on each other.

Your final answer must be only a JSON object: {{"tasks": [ ... ]}} where each task has these
fields: {PLAN_SCHEMA}"""


def coder_prompt(
    *, title: str, description: str, criteria: list[str], target_files: list[str],
    instructions: str = "", feedback: str | None = None,
) -> str:  # fmt: skip
    feedback_block = (
        f"\nPrevious attempt was not accepted. Fix this first:\n{feedback}\n" if feedback else ""
    )
    return f"""Implement this task in the workspace.

Task: {title}
{description}

Acceptance criteria:
{_bullets(criteria)}

Files you are expected to touch: {", ".join(target_files) or "decide from the project"}
{feedback_block}{_with_notes(instructions)}
Steps: read the relevant files, make the changes with write_file or replace_in_file, add or update
tests (*.test.js using node:test), then run the `test` check with run_check and fix failures.
Files only change when you call write_file or replace_in_file: code written in your answer is
discarded, and a task with no file changes is rejected.
Your final answer: a short summary of what you changed and the final check result."""


def reviewer_prompt(
    *, title: str, criteria: list[str], diff: str, check_summary: str, instructions: str = ""
) -> str:
    return f"""You are a strict but fair code reviewer. You check correctness, edge cases, tests
and coding standards, and cite files and lines. You only request changes for real problems.

Review this change for the task "{title}".

Acceptance criteria:
{_bullets(criteria)}

Latest check result:
{check_summary}

Diff against the starting point:
```diff
{diff}
```
{_with_notes(instructions)}
Judge from the diff and the check result above. Approve only if every criterion is met and
the checks pass. Your final answer must be only a JSON object: {REVIEW_SCHEMA}"""


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- none"
