"""Agent roles (plan §6). Planner and Coder are worker agents (`agents.execute.run_worker`, a
LangGraph tool loop) whose system prompts and task prompts live here; the Reviewer is a
structured model call in the run's reflection loop (orchestration.run) whose schema and prompt
live here too. Outputs are JSON validated with Pydantic; the agents' claims are never trusted for
facts we can measure (changed files come from git, check results from the sandbox)."""

import contextlib
import json
import re
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, Field, ValidationError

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


class Citation(BaseModel):
    """What a mission reviewer points at; code verifies it (`missions.evidence`)."""

    file: str | None = None
    line: int | None = None
    quote: str | None = None
    check: str | None = None


class NumberedCitation(Citation):
    finding: int


class CitationAnswer(BaseModel):
    citations: list[NumberedCitation]


class EvidenceFinding(ReviewFinding, Citation):
    pass


class EvidenceReview(ReviewResult):
    """A mission reviewer's answer. The chat run's reviewer keeps the plain `ReviewResult`."""

    findings: list[EvidenceFinding] = Field(default_factory=list)  # type: ignore[assignment]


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

PLANNER_SYSTEM = (
    "You are Planner. You are a senior engineer planning work for other agents. You inspect the "
    "current project files before planning, avoid duplicate or overlapping tasks, and never write "
    "code yourself.\nYour personal goal is: Break a software request into a few small, "
    "independent, testable tasks."
)
CODER_SYSTEM = (
    "You are Coder. You are a careful engineer. You read the current files before editing, "
    "follow the project's coding standards, make targeted edits, write tests for your change, and "
    "run the `test` check before finishing. You never claim results you did not observe.\n"
    "Your personal goal is: Implement one task with small, correct changes and passing tests."
)


# ---------- prompts ----------

PLAN_SCHEMA = json.dumps(Plan.model_json_schema()["$defs"]["PlannedTask"]["properties"])
REVIEW_SCHEMA = '{"verdict": "approved|changes_requested|blocked", "findings": [{"file": "...", "line": 1, "severity": "minor|major|critical", "message": "..."}], "summary": "..."}'  # noqa: E501

EVIDENCE_SCHEMA = '{"verdict": "approved|changes_requested|blocked", "findings": [{"file": "...", "line": 1, "quote": "...", "check": null, "severity": "minor|major|critical", "message": "..."}], "summary": "..."}'  # noqa: E501
CITATION_SCHEMA = (
    '{"citations": [{"finding": 1, "file": "...", "line": 1, "quote": "...", "check": null}]}'
)
EVIDENCE_RULES = """Evidence: a major or critical finding blocks the work only if a program can
verify what it cites. For each one give either
- "file", "line" and "quote": one line of code copied exactly from the diff above. For a removed
  line, quote the removed line. For something missing (a test, a check), quote the line in the
  diff that needs it; or
- "check": the name of a check that FAILED in the check results above, if there are any.
Never cite a check that passed or code the diff does not show."""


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
    *, title: str, criteria: list[str], diff: str, check_summary: str, instructions: str = "",
    evidence: bool = False,
) -> str:  # fmt: skip
    """`evidence`: ask for citations code can verify (missions only: the chat run checks none)."""
    rules, schema = (EVIDENCE_RULES + "\n", EVIDENCE_SCHEMA) if evidence else ("", REVIEW_SCHEMA)
    return f"""You are a strict but fair code reviewer. You check correctness, edge cases, tests
and coding standards, and cite files and lines. You only request changes for real problems.

Review this change for the task "{title}".

Acceptance criteria:
{_bullets(criteria)}

Check results:
{check_summary}

The checks are the project's own commands; each one's job is in its name (install, typecheck,
lint, test, acceptance). Only test and acceptance run tests. An install, typecheck or lint check
that exits 0 passed, even with no output. Do not fail the change for the choice of check
commands unless the acceptance criteria require it.

The diff is the whole change for this task:
```diff
{diff}
```
{_with_notes(instructions)}
Judge the diff against the acceptance criteria. Approve only if every criterion is met and
the checks pass. {rules}Your final answer must be only a JSON object: {schema}"""


def evidence_prompt(*, claims: list[str], reasons: list[str], diff: str, failed: list[str]) -> str:
    """The one question a mission reviewer gets when nothing it cites could be verified."""
    numbered = "\n".join(
        f"{n}. {claim}\n   Not verified: {reason}."
        for n, (claim, reason) in enumerate(zip(claims, reasons, strict=True), 1)
    )
    return f"""You reviewed the change below and asked for changes, but what your findings cite
could not be verified.

Your findings:
{numbered}

Checks that failed: {", ".join(failed) or "none"}

```diff
{diff}
```

{EVIDENCE_RULES}
Give the citation for each finding that is a real problem, by its number. Leave out a finding you
cannot support: do not cite an unrelated line.
Your final answer must be only a JSON object: {CITATION_SCHEMA}"""


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- none"
