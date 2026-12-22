"""Validators: independent checks at the end of a milestone (PRD §8.5, §9.5).

A validator is read-only and returns a `ValidatorReport`. Facts come from the sandbox and git,
not from the model's say-so: the scrutiny validator runs the project's test, typecheck and lint
in the sandbox and has one review subagent per feature; the security validator scans the added
lines for secrets deterministically and asks a reviewer model to look at the diff.

A validator that cannot do its job (no provider answered, no valid verdict) reports `needs_user`.
It never reports `pass` for work it did not check.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.agents import roles
from app.agents.chat_model import HexChatModel
from app.agents.persona import get_persona
from app.agents.variants import Variant, apply
from app.context.project_notes import (
    join_notes,
    project_instructions,
    project_memory_for_run,
)
from app.context.redact import find_secrets, is_secret_file
from app.missions import evidence
from app.missions.models import CommandResult, Finding, ValidatorReport
from app.orchestration.graph import StructuredResult, run_agent, structured_call
from app.orchestration.services import Services
from app.providers.assignments import route_for
from app.providers.router import CallContext
from app.sandbox.runner import CheckOutcome, accepted, check_summary
from app.telemetry.hub import TelemetryHub
from app.workspace import git

T = TypeVar("T", bound=BaseModel)
MAX_DIFF_CHARS = 12_000
OUTPUT_IN_REPORT = 1500
BLOCKING = ("major", "critical")
STANDARD_CHECKS = ("test", "typecheck", "lint")
ACCEPTANCE_DIR = "tests/acceptance"
_CONTRACT_ID = re.compile(r"VC-\d+(?:\.\d+)*")
# The report name of the scan when it runs without the security reviewer.
SECRET_SCAN = "secret-scan"
# Source code, where an unquoted value is an expression and not a secret. JSON quotes every value.
CODE_SUFFIXES = frozenset(
    ".js .jsx .mjs .cjs .ts .tsx .mts .cts .vue .svelte .py .go .rs .java .kt .swift .rb .php "
    ".cs .c .h .cpp .hpp .dart .scala .html .htm .json".split()
)
# They name the settings an app reads, without values; their lines are scanned like any other.
EXAMPLE_FILES = frozenset({".env.example", ".env.sample", ".env.template"})
DEPENDENCY_FILES = frozenset(
    {
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "requirements.txt",
        "pyproject.toml",
        "uv.lock",
        "Pipfile",
        "go.mod",
        "Cargo.toml",
        "Gemfile",
        "composer.json",
    }
)


SECURITY_REVIEW = "security review"  # a contract criterion's `how` that only this reviewer covers
LOCK_FILES = frozenset(
    {
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "uv.lock",
        "poetry.lock",
        "Pipfile.lock",
        "Cargo.lock",
        "Gemfile.lock",
        "composer.lock",
        "go.sum",
    }
)


@dataclass(frozen=True)
class FeatureSnap:
    key: str
    title: str
    persona: str
    expected_behavior: list[str]
    commit: str | None  # its latest checkpoint; None when it was never built
    commits: tuple[str, ...] = ()  # all its checkpoints: the first build and every rework
    skipped: bool = False  # what was built stays in the project, but nobody works on it again

    @property
    def history(self) -> tuple[str, ...]:
        return self.commits or ((self.commit,) if self.commit else ())


@dataclass
class ValidationContext:
    services: Services
    mission_id: object
    run_id: object
    worktree: Path
    telemetry: TelemetryHub
    # The sandbox: run a named check, and read the project's check commands as they are now.
    run_check: Callable[[str], Awaitable[CheckOutcome]]
    load_checks: Callable[[], Awaitable[dict[str, str]]]
    # This milestone's validation-contract criteria, as stored on the mission.
    criteria: list[dict] = field(default_factory=list)  # type: ignore[type-arg]
    acceptance_ready: bool = False
    # The prompt variant the mission runs under: applied to the persona a reviewer is built from,
    # and recorded on its model calls.
    variant: Variant | None = None


async def _notes(vc: ValidationContext) -> str:
    """What the project tells a reviewer: its own instructions and H.E.X's memory of it."""
    return join_notes(
        await run_in_threadpool(project_instructions, vc.worktree),
        await project_memory_for_run(vc.services.sessionmaker, vc.run_id),  # type: ignore[arg-type]
    )


def _blocked(errors: list[str]) -> roles.EvidenceReview:
    return roles.EvidenceReview(
        verdict="blocked", summary="The reviewer did not produce a valid verdict."
    )


async def _call(
    vc: ValidationContext,
    schema: type[T],
    fallback: Callable[[list[str]], T],
    *,
    agent: str,
    persona_id: str,
    prompt: str,
) -> StructuredResult[T]:
    """One structured model call as a reviewer persona."""
    async with vc.services.sessionmaker() as session:
        route = await route_for(session, persona_id)
    llm = HexChatModel(
        router=vc.services.providers,
        ctx=CallContext(
            run_id=vc.run_id,  # type: ignore[arg-type]
            agent_id=agent,
            route=route,
            persona_id=persona_id,
            variant_id=vc.variant.id if vc.variant else None,
        ),
        purpose="reviewer",
        max_tokens=2048,
    )
    name = re.sub(r"\W", "_", agent)
    return await run_agent(
        name,
        lambda: structured_call(
            llm,
            schema,
            prompt,
            agent=name,
            fallback=fallback,
            telemetry=vc.telemetry,
            user_message=f"Review: {agent}",
        ),
        telemetry=vc.telemetry,
        parent="validator",
    )


async def _ask(
    vc: ValidationContext, *, agent: str, persona_id: str, prompt: str
) -> tuple[roles.EvidenceReview, bool]:
    """One review by a model: (verdict, available). `available` is False when no provider produced a
    valid verdict, which a validator must report as needs_user, never as a pass."""
    result = await _call(
        vc, roles.EvidenceReview, _blocked, agent=agent, persona_id=persona_id, prompt=prompt
    )
    available = result.status != "fallback" and result.value.verdict != "blocked"
    return result.value, available


async def _ask_evidence(
    vc: ValidationContext, *, agent: str, persona_id: str, prompt: str
) -> list[roles.NumberedCitation] | None:
    """The citations a reviewer gives when asked for them; None when it did not answer."""
    result = await _call(
        vc,
        roles.CitationAnswer,
        lambda errors: roles.CitationAnswer(citations=[]),
        agent=agent,
        persona_id=persona_id,
        prompt=prompt,
    )
    return None if result.status == "fallback" else result.value.citations


def _claims(review: roles.EvidenceReview) -> list[roles.EvidenceFinding]:
    """The reviewer's findings, plus a major one when it asked for changes without a blocking
    finding (so a request for changes can never be lost)."""
    claims = list(review.findings)
    if review.verdict == "changes_requested" and not any(c.severity in BLOCKING for c in claims):
        message = review.summary or "The reviewer requested changes."
        claims.append(roles.EvidenceFinding(severity="major", message=message))
    return claims


async def _review(
    vc: ValidationContext,
    *,
    agent: str,
    persona_id: str,
    prompt: str,
    diff: str,
    feature_id: str | None = None,
    failed: frozenset[str] = frozenset(),
    ask_user_if_critical: bool = False,
) -> tuple[list[Finding], bool]:
    """One review whose major and critical findings block only with evidence code can verify in
    `diff` (as shown to the reviewer) or `failed` (this round's failed checks): (findings,
    available). When none of them has any, the reviewer is asked for it once. What stays
    unverified is kept as a minor finding that says so. No answer to that question counts as an
    unavailable reviewer: a request for changes nobody settled is not a pass. With
    `ask_user_if_critical`, an unverified critical finding is always asked about, and is left to
    the user if it stays unverified."""
    review, available = await _ask(vc, agent=agent, persona_id=persona_id, prompt=prompt)
    claims = _claims(review)
    proofs = {
        i: evidence.verify(c, diff, failed) for i, c in enumerate(claims) if c.severity in BLOCKING
    }
    order = [i for i, p in proofs.items() if not p.ok]
    critical = ask_user_if_critical and any(claims[i].severity == "critical" for i in order)
    if available and order and (critical or len(order) == len(proofs)):
        citations = await _ask_evidence(
            vc,
            agent=agent,
            persona_id=persona_id,
            prompt=roles.evidence_prompt(
                claims=[f"[{claims[i].severity}] {claims[i].message}" for i in order],
                reasons=[proofs[i].text for i in order],
                diff=diff,
                failed=sorted(failed),
            ),
        )
        available = citations is not None
        for cited in citations or []:
            if 1 <= cited.finding <= len(order) and not proofs[order[cited.finding - 1]].ok:
                proofs[order[cited.finding - 1]] = evidence.verify(cited, diff, failed)
    return [
        _finding(c, proofs.get(i), feature_id, ask_user_if_critical) for i, c in enumerate(claims)
    ], available


def _finding(
    claim: roles.EvidenceFinding,
    proof: evidence.Proof | None,
    feature_id: str | None,
    ask_user_if_critical: bool,
) -> Finding:
    finding = Finding(
        feature_id=feature_id,
        file=claim.file,
        line=claim.line,
        severity=claim.severity,
        message=claim.message,
    )
    if proof is None:  # never blocks, so nothing was verified
        return finding
    if proof.ok:
        finding.evidence = proof.text
        if proof.file:
            finding.file, finding.line = proof.file, proof.line
        return finding
    finding.severity = "minor"
    if ask_user_if_critical and claim.severity == "critical":
        finding.needs_decision = True
        finding.message += (
            f" (Not verified, so you decide: the reviewer called this critical, but {proof.text}.)"
        )
        return finding
    finding.message += (
        f" (Not verified, so it does not block: the reviewer called this {claim.severity}, but "
        f"{proof.text}.)"
    )
    return finding


def _verdict(findings: list[Finding], unavailable: bool) -> str:
    if any(f.severity in BLOCKING for f in findings):
        return "fail"
    return "needs_user" if unavailable or any(f.needs_decision for f in findings) else "pass"


def _check_line(name: str, outcome: CheckOutcome) -> str:
    """One line for the reviewer. Only `test` is judged on whether tests ran; the summary of
    another check must not say it needs a test runner (a free model then asked for one on lint)."""
    if name == "test":
        return check_summary(outcome).splitlines()[0]
    if outcome.exit_code is None:
        return f"{name}: did not complete ({outcome.error})"
    return f"{name}: " + ("passed" if outcome.passed else f"FAILED (exit {outcome.exit_code})")


def _shown(diff: str) -> str:
    """The diff as a reviewer sees it. When it is too long, lock files go last: nobody reviews
    them, and one can fill the whole limit and hide the code."""
    if len(diff) <= MAX_DIFF_CHARS:
        return diff
    files = re.split(r"^(?=diff --git )", diff, flags=re.MULTILINE)
    files.sort(key=lambda text: Path(text.split("\n", 1)[0]).name in LOCK_FILES)
    return "".join(files)[:MAX_DIFF_CHARS] + "\n" + evidence.TRUNCATED


# ---------- scrutiny ----------


async def run_scrutiny(
    vc: ValidationContext, milestone_key: str, features: list[FeatureSnap]
) -> ValidatorReport:
    """Test, typecheck and lint in the sandbox, plus one review per feature."""
    findings: list[Finding] = []
    commands: list[CommandResult] = []
    summaries: list[str] = []
    failed: set[str] = set()
    checks = await vc.load_checks()

    if "test" not in checks:
        findings.append(
            Finding(
                severity="major",
                message="The project defines no `test` check, so nothing shows the milestone "
                "works.",
            )
        )
    for name in STANDARD_CHECKS:
        if name not in checks:
            continue
        outcome = await vc.run_check(name)
        commands.append(
            CommandResult(
                command=checks[name],
                exit_code=outcome.exit_code if outcome.exit_code is not None else -1,
                duration_s=outcome.duration_ms / 1000,
                summary=outcome.output_tail[-OUTPUT_IN_REPORT:],
            )
        )
        summaries.append(_check_line(name, outcome))
        passed = accepted(outcome) if name == "test" else outcome.passed
        if not passed:
            failed.add(name)
            findings.append(
                Finding(
                    severity="critical" if name in ("test", "typecheck") else "major",
                    message=f"The `{name}` check failed"
                    + (" (it ran no tests)." if outcome.passed else "."),
                    evidence=check_summary(outcome),
                )
            )

    reviewed = [f for f in features if f.commit]
    unavailable = False
    results = await asyncio.gather(
        *(
            _review_feature(vc, f, "; ".join(summaries) or "no checks ran", frozenset(failed))
            for f in reviewed
        )
    )
    for feature, (reviewer_findings, available) in zip(reviewed, results, strict=True):
        findings.extend(reviewer_findings)
        unavailable = unavailable or not available
        if not available:
            findings.append(
                Finding(
                    feature_id=feature.key,
                    severity="info",
                    message="The reviewer for this feature was unavailable: its review is not "
                    "complete.",
                )
            )
    return ValidatorReport(
        validator="code-reviewer",
        milestone_id=milestone_key,
        verdict=_verdict(findings, unavailable),  # type: ignore[arg-type]
        findings=findings,
        commands=commands,
    )


async def _review_feature(
    vc: ValidationContext,
    feature: FeatureSnap,
    check_line: str,
    failed: frozenset[str] = frozenset(),
) -> tuple[list[Finding], bool]:
    assert feature.commit is not None
    diff = _shown(await run_in_threadpool(git.changes_diff, vc.worktree, feature.history))
    prompt = roles.reviewer_prompt(
        title=feature.title,
        criteria=feature.expected_behavior,
        diff=diff or "(no changes)",
        check_summary=check_line,
        instructions=await _notes(vc),
        evidence=True,
    )
    return await _review(
        vc,
        agent=f"review-{feature.key}",
        persona_id="code-reviewer",
        prompt=prompt,
        diff=diff,
        feature_id=feature.key,
        failed=failed,
    )


# ---------- security ----------


def _diff_path(name: str) -> str:
    """The path in a diff header: git ends a name with a space in a tab, and quotes and escapes one
    with special characters."""
    name = name.rstrip("\t")
    if name.startswith('"'):
        raw = name[1:-1].encode().decode("unicode_escape").encode("latin-1")
        name = raw.decode(errors="replace")
    return name.removeprefix("b/")


def added_lines(diff: str) -> list[tuple[str, int, str]]:
    """(file, line number, text) of every line a unified diff adds."""
    out: list[tuple[str, int, str]] = []
    path, number = "", 0
    for line in diff.split("\n"):  # splitlines() would also break a line at a form feed
        if line.startswith(("+++ b/", '+++ "b/')):
            path = _diff_path(line[4:])
        elif line.startswith("@@"):
            match = re.search(r"\+(\d+)", line)
            number = int(match.group(1)) if match else 0
        elif line.startswith("+"):
            out.append((path, number, line[1:]))
            number += 1
        elif line.startswith(" "):
            number += 1
    return out


def changed_files(diff: str) -> list[str]:
    """The files a diff adds or changes, binary ones (which have no `+++` line) included."""
    names = re.finditer(
        r"^(?:\+\+\+ (\"?b/.+)|Binary files .+? and (\"?b/.+) differ)$", diff, re.MULTILINE
    )
    return [_diff_path(m[1] or m[2]) for m in names]


def _milestone_diff(worktree: Path, features: list[FeatureSnap]) -> str:
    """Everything the milestone's own checkpoints changed, reworks and skipped features included:
    what a skipped feature had built is still in the project. Empty when nothing was built."""
    commits = [c for f in features for c in f.history]
    return git.changes_diff(worktree, commits) if commits else ""


def scan_secrets(diff: str) -> list[Finding]:
    """The deterministic scan of a diff for secret files and secrets in added lines."""
    findings: list[Finding] = []
    for path in changed_files(diff):
        if is_secret_file(path) and Path(path).name not in EXAMPLE_FILES:
            findings.append(
                Finding(
                    file=path,
                    severity="critical",
                    message="A file that normally holds secrets was added to the project.",
                )
            )
    lines = added_lines(diff)
    for i, (path, number, text) in enumerate(lines):
        if "PRIVATE KEY-----" in text:  # the key itself is on the lines below its header
            text = "\n".join([text, *(t for p, _, t in lines[i + 1 : i + 3] if p == path)])
        for kind in find_secrets(text, code=Path(path).suffix.lower() in CODE_SUFFIXES):
            findings.append(
                Finding(
                    file=path,
                    line=number,
                    severity="critical",
                    message=f"The line looks like it contains {kind}. Secrets must not be "
                    "committed: read them from the environment.",
                )
            )
    return findings


async def run_secret_scan(
    vc: ValidationContext, milestone_key: str, features: list[FeatureSnap]
) -> ValidatorReport:
    """The scan alone, for a milestone the security reviewer does not check. No model is asked."""
    findings = scan_secrets(await run_in_threadpool(_milestone_diff, vc.worktree, features))
    return ValidatorReport(
        validator=SECRET_SCAN,
        milestone_id=milestone_key,
        verdict=_verdict(findings, False),  # type: ignore[arg-type]
        findings=findings,
    )


async def run_security(
    vc: ValidationContext, milestone_key: str, features: list[FeatureSnap]
) -> ValidatorReport:
    """A deterministic scan for committed secrets and risky files, then a model's security
    review."""
    if not any(f.commit for f in features):
        return ValidatorReport(validator="security", milestone_id=milestone_key, verdict="pass")
    diff = await run_in_threadpool(_milestone_diff, vc.worktree, features)
    files = changed_files(diff)
    findings = scan_secrets(diff)
    dependency_files = [p for p in files if Path(p).name in DEPENDENCY_FILES]
    if dependency_files:
        findings.append(
            Finding(
                severity="info",
                message="Dependencies changed in " + ", ".join(dependency_files) + ".",
            )
        )

    mine = [c for c in vc.criteria if c.get("how") == SECURITY_REVIEW]
    criteria = [f"- {c['id']}: {c['text']}" for c in mine]
    agreed = (
        "\nAlso check what was agreed with the user:\n" + "\n".join(criteria) if criteria else ""
    )
    persona = apply(get_persona("security"), vc.variant)
    prompt = f"""{persona.instructions.strip()}

Review this diff of the milestone "{milestone_key}" for security problems: injection, broken
authentication or authorization, exposed secrets, unsafe dependencies and unsafe configuration.
Only report real problems.{agreed}
{await _notes(vc)}
Files changed: {", ".join(files) or "none"}
Dependency files changed: {", ".join(dependency_files) or "none"}

```diff
{_shown(diff)}
```

{roles.EVIDENCE_RULES}
Your final answer must be only a JSON object: {roles.EVIDENCE_SCHEMA}"""
    reviewer_findings, available = await _review(
        vc,
        agent="security-review",
        persona_id="security",
        prompt=prompt,
        diff=_shown(diff),
        ask_user_if_critical=True,
    )
    findings.extend(reviewer_findings)
    if not available:
        findings.append(
            Finding(
                severity="info",
                message="The security reviewer was unavailable: only the automatic scan "
                "is complete.",
            )
        )
    return ValidatorReport(
        validator="security",
        milestone_id=milestone_key,
        verdict=_verdict(findings, not available),  # type: ignore[arg-type]
        findings=findings,
    )


# ---------- QA ----------


async def run_qa(
    vc: ValidationContext, milestone_key: str, features: list[FeatureSnap]
) -> ValidatorReport:
    """Run the acceptance tests QA wrote from the validation contract, in the sandbox. Criteria
    that need a browser are reported as not checked (browser testing is not available yet):
    they are never counted as passing."""
    findings: list[Finding] = []
    commands: list[CommandResult] = []
    unavailable = False
    checks = await vc.load_checks()
    acceptance_dir = vc.worktree / ACCEPTANCE_DIR
    has_tests = acceptance_dir.is_dir() and any(p.is_file() for p in acceptance_dir.rglob("*"))

    if not vc.acceptance_ready or not has_tests:
        unavailable = True
        findings.append(
            Finding(
                severity="info",
                message="QA has not written acceptance tests for this milestone, so nothing "
                "was checked against the validation contract.",
            )
        )
    elif "acceptance" not in checks:
        unavailable = True
        findings.append(
            Finding(
                severity="info",
                message="The project defines no `acceptance` check, so the acceptance tests "
                "cannot run. Add one to .hex/project.json.",
            )
        )
    else:
        outcome = await vc.run_check("acceptance")
        commands.append(
            CommandResult(
                command=checks["acceptance"],
                exit_code=outcome.exit_code if outcome.exit_code is not None else -1,
                duration_s=outcome.duration_ms / 1000,
                summary=outcome.output_tail[-OUTPUT_IN_REPORT:],
            )
        )
        if not accepted(outcome):
            refs = list(dict.fromkeys(_CONTRACT_ID.findall(outcome.output_tail)))
            reason = "ran no tests" if outcome.passed else "failed"
            if refs:
                findings.extend(
                    Finding(
                        severity="critical",
                        message=f"The acceptance check {reason} for {ref}.",
                        contract_ref=ref,
                        evidence=check_summary(outcome),
                    )
                    for ref in refs
                )
            else:
                findings.append(
                    Finding(
                        severity="critical",
                        message=f"The acceptance check {reason}.",
                        evidence=check_summary(outcome),
                    )
                )

    unchecked = [c["id"] for c in vc.criteria if c.get("how") == "browser"]
    if unchecked:
        findings.append(
            Finding(
                severity="info",
                message="Not checked (browser testing is not available in this build): "
                + ", ".join(unchecked),
            )
        )
    return ValidatorReport(
        validator="qa",
        milestone_id=milestone_key,
        verdict=_verdict(findings, unavailable),  # type: ignore[arg-type]
        findings=findings,
        commands=commands,
    )


VALIDATORS: dict[str, Callable[..., Awaitable[ValidatorReport]]] = {
    "qa": run_qa,
    "code-reviewer": run_scrutiny,
    "security": run_security,
}
