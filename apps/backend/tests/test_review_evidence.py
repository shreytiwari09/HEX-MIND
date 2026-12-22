"""A reviewer's complaint blocks a milestone only when code can verify what it cites: a check that
failed in this round, or a line of the diff the reviewer was shown. Only the models are faked."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.agents import roles
from app.agents.roles import Citation, EvidenceFinding, EvidenceReview
from app.missions import evidence, validators
from app.missions.models import Finding
from app.sandbox.runner import CheckOutcome

DIFF = """diff --git a/src/todos.js b/src/todos.js
--- a/src/todos.js
+++ b/src/todos.js
@@ -10,5 +10,6 @@ function main() {
 const list = []
-  if (!title) throw new Error('empty')
-  list.push(title)
+  const item = { title }
+  list.push(item)
+  return item
 }
 module.exports = { addTodo }
diff --git a/src/old file.js b/src/old file.js
deleted file mode 100644
--- a/src/old file.js\t
+++ /dev/null
@@ -1,2 +0,0 @@
--- counter
-legacy()
"""


def cite(**kwargs: Any) -> evidence.Proof:
    return evidence.verify(Citation(**kwargs), DIFF, frozenset({"lint"}))


@pytest.mark.parametrize(
    ("citation", "line"),
    [
        ({"quote": "list.push(item)", "line": 12}, 12),
        ({"quote": "+  list.push( item )", "line": 90}, 12),  # wrong number, diff marker, spacing
        ({"quote": "const item = { title }\nlist.push(item)"}, 11),
        ({"quote": "const list = []\nconst item = { title }"}, 10),  # around removed lines
        ({"quote": "-  list.push(title)\n+  const item = { title }"}, 11),
        ({"quote": "if (!title) throw new Error('empty')"}, 11),  # a removed line
        ({"line": 13}, 13),  # no quote: a line the diff shows
        ({"line": 17}, 15),  # slightly off: the nearest shown line
        ({"quote": "}", "line": 14}, 14),  # too short to say anything: the line decides
    ],
)
def test_a_line_of_the_diff_is_evidence(citation: dict[str, Any], line: int) -> None:
    proof = cite(file="src/todos.js", **citation)
    assert (proof.ok, proof.file, proof.line) == (True, "src/todos.js", line), proof.text


@pytest.mark.parametrize("file", ["a/src/todos.js", "./src/todos.js", "todos.js", "src/todos.js:9"])
def test_the_file_may_be_written_in_the_usual_ways(file: str) -> None:
    assert cite(file=file, quote="list.push(item)").file == "src/todos.js"


def test_a_deleted_file_can_be_cited() -> None:
    assert cite(file="src/old file.js", quote="legacy()").ok
    assert cite(file="src/old file.js", quote="-- counter").ok  # not mistaken for a header


@pytest.mark.parametrize(
    "citation",
    [
        {},
        {"file": "src/todos.js"},
        {"file": "src/todos.js", "line": 90},
        {"file": "src/todos.js", "line": 12, "quote": "eval(userInput)"},  # invented code
        {"file": "src/other.js", "line": 12, "quote": "list.push(item)"},
        {"check": "test"},  # it did not fail
    ],
)
def test_anything_else_is_not_evidence_and_says_why(citation: dict[str, Any]) -> None:
    proof = cite(**citation)
    assert not proof.ok and proof.text


def test_a_check_is_evidence_only_when_it_failed_and_an_empty_diff_speaks_for_itself() -> None:
    assert cite(check="`lint` check").ok
    assert evidence.verify(Citation(), "", frozenset()).ok


@pytest.mark.parametrize(
    "quote",
    [
        'throw new Error("empty")',  # other quote marks
        "throw new Error(\\'empty\\')",  # escaped once too often
        "const item = { title };",  # a semicolon the code does not have
        "const item = { ti...",  # cut short
        "const item = { ti…",
    ],
)
def test_a_quote_may_differ_in_quote_marks_escapes_and_its_end(quote: str) -> None:
    assert cite(file="src/todos.js", quote=quote).ok


def test_a_quote_without_a_file_counts_when_one_file_has_it() -> None:
    proof = cite(quote="list.push(item)")
    assert (proof.ok, proof.file, proof.line) == (True, "src/todos.js", 12)
    twice = DIFF + DIFF.replace("src/todos.js", "src/copy.js")
    assert not evidence.verify(Citation(quote="list.push(item)"), twice, frozenset()).ok


NO_LINES = """diff --git a/src/empty file.js b/src/empty file.js
new file mode 100644
index 0000000..e69de29
diff --git a/server.p12 b/server.p12
new file mode 100644
index 0000000..1234567
Binary files /dev/null and b/server.p12 differ
"""


def test_a_changed_file_with_no_lines_to_show_is_proven_by_its_name() -> None:
    for file in ("src/empty file.js", "server.p12"):
        proof = evidence.verify(Citation(file=file), NO_LINES + DIFF, frozenset())
        assert (proof.ok, proof.file) == (True, file)
    # Cut off before its lines, a file proves nothing.
    cut = DIFF + "diff --git a/src/cut.js b/src/cut.js\n" + evidence.TRUNCATED
    assert not evidence.verify(Citation(file="src/cut.js"), cut, frozenset()).ok


# ---------- the review ----------

BAD = EvidenceFinding(severity="major", message="lint must run the tests", check="lint")
REAL = EvidenceFinding(
    severity="major",
    message="empty titles are accepted",
    file="src/todos.js",
    quote="list.push(item)",
)


def asks(*findings: EvidenceFinding, **kwargs: Any) -> EvidenceReview:
    return EvidenceReview(verdict="changes_requested", findings=list(findings), **kwargs)


async def review(
    monkeypatch: pytest.MonkeyPatch,
    first: EvidenceReview,
    citations: list[roles.NumberedCitation] | None = None,
    *,
    available: bool = True,
    security: bool = False,
) -> tuple[str, list[Finding], list[str]]:
    """The verdict, the findings and the evidence requests; `citations` None: no answer to one."""
    requests: list[str] = []

    async def ask(vc: Any, **kwargs: Any) -> Any:
        return first, available

    async def ask_evidence(vc: Any, *, agent: str, persona_id: str, prompt: str) -> Any:
        requests.append(prompt)
        return citations

    monkeypatch.setattr(validators, "_ask", ask)
    monkeypatch.setattr(validators, "_ask_evidence", ask_evidence)
    findings, answered = await validators._review(
        SimpleNamespace(),  # type: ignore[arg-type]
        agent="review-f1",
        persona_id="code-reviewer",
        prompt="p",
        diff=DIFF,
        feature_id="f1",
        ask_user_if_critical=security,
    )
    return validators._verdict(findings, not answered), findings, requests


async def test_a_verified_complaint_blocks_without_a_second_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verdict, [finding, other], requests = await review(monkeypatch, asks(REAL, BAD))
    assert (verdict, requests) == ("fail", [])
    assert (finding.severity, finding.file, finding.line) == ("major", "src/todos.js", 12)
    assert finding.evidence and "src/todos.js:12" in finding.evidence
    assert other.severity == "minor" and "does not block" in other.message


async def test_a_complaint_without_evidence_gets_one_question_then_stays_as_a_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verdict, [finding], requests = await review(monkeypatch, asks(BAD), [])
    assert verdict == "pass" and len(requests) == 1
    assert "1. [major] lint must run the tests" in requests[0] and "list.push(item)" in requests[0]
    assert (finding.severity, finding.feature_id) == ("minor", "f1")
    assert finding.message.startswith("lint must run the tests")
    assert "called this major" in finding.message and "`lint` did not fail" in finding.message


async def test_evidence_given_when_asked_makes_the_complaint_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = [roles.NumberedCitation(finding=2, file="src/todos.js", quote="list.push(item)")]
    vague = EvidenceFinding(severity="critical", message="empty titles")
    verdict, findings, _ = await review(monkeypatch, asks(BAD, vague), answer)
    assert verdict == "fail"
    assert [(f.severity, f.line) for f in findings] == [("minor", None), ("critical", 12)]


async def test_a_request_for_changes_with_no_blocking_finding_is_kept_and_asked_about(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    style = EvidenceFinding(severity="minor", message="style")
    verdict, findings, requests = await review(
        monkeypatch, asks(style, summary="Handle the empty title."), []
    )
    assert verdict == "pass" and "1. [major] Handle the empty title." in requests[0]
    assert findings[0].message == "style"
    assert findings[1].message.startswith("Handle the empty title. (Not verified")


async def test_no_answer_to_the_evidence_question_is_never_a_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verdict, [finding], _ = await review(monkeypatch, asks(BAD), None)
    assert verdict == "needs_user" and "lint must run the tests" in finding.message


async def test_only_an_unproven_critical_security_problem_is_left_to_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vague = EvidenceFinding(severity="critical", message="passwords can be stolen")

    verdict, [finding], requests = await review(monkeypatch, asks(vague), [], security=True)
    assert verdict == "needs_user" and len(requests) == 1  # it was asked for proof first
    assert finding.needs_decision and finding.severity == "minor"  # no builder is sent back
    assert "critical" in finding.message and "you decide" in finding.message
    assert "does not block" not in finding.message

    for complaint, by_security in ((BAD, True), (vague, False)):
        verdict, [finding], _ = await review(monkeypatch, asks(complaint), [], security=by_security)
        assert verdict == "pass" and not finding.needs_decision

    proof = [roles.NumberedCitation(finding=1, file="src/todos.js", quote="list.push(item)")]
    verdict, [finding], _ = await review(monkeypatch, asks(vague), proof, security=True)
    assert (verdict, finding.severity, finding.needs_decision) == ("fail", "critical", False)


async def test_an_unavailable_reviewer_is_not_asked_again_and_never_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocked = EvidenceReview(verdict="blocked", findings=[BAD])
    verdict, _, requests = await review(monkeypatch, blocked, [], available=False)
    assert (verdict, requests) == ("needs_user", [])


async def test_a_failed_check_blocks_even_when_the_reviewer_approves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[frozenset[str]] = []

    async def load_checks() -> dict[str, str]:
        return {"test": "node --test", "lint": "exit 3"}

    async def run_check(name: str) -> CheckOutcome:
        if name == "lint":
            return CheckOutcome("lint", 3, 1, "")
        return CheckOutcome("test", 0, 1, "# tests 1\n# pass 1\n")

    async def reviewed(vc: Any, feature: Any, check_line: str, failed: frozenset[str]) -> Any:
        seen.append(failed)
        return [], True

    monkeypatch.setattr(validators, "_review_feature", reviewed)
    vc = SimpleNamespace(load_checks=load_checks, run_check=run_check, worktree=Path("."))
    snap = validators.FeatureSnap("f1", "Feature", "backend", [], "abc")
    report = await validators.run_scrutiny(vc, "m1", [snap])  # type: ignore[arg-type]
    assert report.verdict == "fail"
    assert [f.message for f in report.findings] == ["The `lint` check failed."]
    assert seen == [frozenset({"lint"})]


def test_only_mission_reviewers_are_asked_for_evidence() -> None:
    common = {"title": "t", "criteria": ["c"], "diff": "+x", "check_summary": "ok"}
    chat = roles.reviewer_prompt(**common)  # type: ignore[arg-type]
    mission = roles.reviewer_prompt(**common, evidence=True)  # type: ignore[arg-type]
    assert '"quote"' in mission and "missing" in mission and '"check"' in mission
    assert '"quote"' not in chat and chat.endswith(roles.REVIEW_SCHEMA)
    assert "quote" not in roles.ReviewResult.model_json_schema()["$defs"]["ReviewFinding"]
