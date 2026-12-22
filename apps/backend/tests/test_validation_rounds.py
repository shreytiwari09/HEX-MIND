"""What a milestone's validation must never lose: a critical security problem nobody proved, a
problem whose fix was interrupted or skipped, and the line between this mission's work and the
user's own history. Missions run for real; only the models are scripted."""

import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.db.models import Need
from app.missions import validators
from app.missions.validators import FeatureSnap
from app.workspace import git
from tests.conftest import ScriptedAdapter, use_adapter
from tests.test_mission_runner import GOOD, Script, approve, finish, load, needs, new_mission
from tests.test_run_workflow import TODOS_JS
from tests.test_validators import (
    SECRET,
    Validators,
    milestone_statuses,
    needs_docker,
    plan_with_validators,
    reports,
    request_changes,
)

REWORKED = [("src/todos.js", TODOS_JS + "// reworked\n")]
CRITICAL = {"severity": "critical", "message": "passwords can be stolen"}
APPROVED = {"verdict": "approved"}


def script(rework: list[tuple[str, str]], first: list[tuple[str, str]] | None = None) -> Script:
    """The first feature is built, then reworked with `rework` whenever it is sent back."""
    return Script(
        {
            ("Todo model", 0): first or GOOD["Todo model"],
            ("Todo model", 1): rework,
            ("Filter helper", 0): GOOD["Filter helper"],
        }
    )


async def start(
    app: FastAPI, client: httpx.AsyncClient, root: Path, play: Validators, names: list[str]
) -> str:
    use_adapter(app, ScriptedAdapter(play))
    mission = await new_mission(client, root, plan_with_validators(names))
    await approve(client, mission)
    await finish(app)
    return str(mission["id"])


async def answer(app: FastAPI, client: httpx.AsyncClient, need: Need, action: str) -> None:
    answered = await client.post(f"/api/needs/{need.id}/answer", json={"action": action})
    assert answered.status_code == 200, answered.text
    await finish(app)


async def open_need(app: FastAPI, mission_id: str) -> Need:
    [need] = [n for n in await needs(app, mission_id) if n.status == "open"]
    return need


@needs_docker
@pytest.mark.parametrize("proven_by", ["security", "code-reviewer"])
async def test_an_unproven_critical_survives_the_fix_round_another_finding_started(
    app: FastAPI, client: httpx.AsyncClient, repo: Path, proven_by: str
) -> None:
    play = Validators(script(REWORKED))
    proven = request_changes("the name is wrong")
    if proven_by == "security":
        proven["findings"].append(CRITICAL)
        play.security = [proven, APPROVED]
    else:
        play.security = [{"verdict": "changes_requested", "findings": [CRITICAL]}, APPROVED]
        play.feature_reviews["Todo model"] = [proven, APPROVED]
    mission_id = await start(app, client, repo, play, ["code-reviewer", "security"])

    assert (await milestone_statuses(app))["m1-model"] == "completed"  # not "passed"
    assert "evidence" in play.seen  # the critical was asked for proof beside a proven finding
    need = await open_need(app, mission_id)
    assert need.kind == "security_unproven"
    [line] = need.evidence["findings"]  # the finding that was fixed is not the user's to decide
    assert line.startswith("[security, critical, not proven]") and CRITICAL["message"] in line

    await answer(app, client, need, "accept")
    assert (await load(app, mission_id))[0].status == "completed"
    assert (await milestone_statuses(app))["m1-model"] == "accepted"


@needs_docker
async def test_a_milestone_that_failed_also_shows_the_unproven_critical_before_you_accept(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    play = Validators(script(REWORKED))
    play.security = [{"verdict": "changes_requested", "findings": [CRITICAL]}, APPROVED]
    play.feature_reviews["Todo model"] = [request_changes("the name is wrong")]
    mission_id = await start(app, client, repo, play, ["code-reviewer", "security"])

    need = await open_need(app, mission_id)
    assert need.kind == "milestone_failed"
    first, second = need.evidence["findings"]
    assert "critical, not proven" in first and CRITICAL["message"] in first
    assert second == "[code-reviewer, major] src/todos.js:1: the name is wrong"


@needs_docker
async def test_a_fix_that_failed_is_validated_again_after_retry(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    play = Validators(script([]))  # the rework changes nothing, so it is rejected
    play.feature_reviews["Todo model"] = [
        request_changes("the name is wrong"),
        request_changes("the name is wrong"),
        APPROVED,
    ]
    mission_id = await start(app, client, repo, play, ["code-reviewer"])
    need = await open_need(app, mission_id)
    assert need.kind == "feature_failed"

    await answer(app, client, need, "retry")
    # The problem is still in the code: it is found again instead of passing unseen.
    assert (await milestone_statuses(app))["m1-model"] == "completed"
    need = await open_need(app, mission_id)
    assert need.kind == "feature_failed"

    await answer(app, client, need, "retry")  # this time the reviewer is satisfied
    row, features, _ = await load(app, mission_id)
    assert row.status == "completed" and features["todo-model"].status == "done"
    assert (await milestone_statuses(app))["m1-model"] == "passed"


@needs_docker
async def test_skipping_the_fix_of_a_leaked_key_does_not_pass_the_milestone(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    leak = f'const apiKey = "{SECRET}"\n' + TODOS_JS
    play = Validators(script([], first=[("src/todos.js", leak), GOOD["Todo model"][1]]))
    mission_id = await start(app, client, repo, play, [])
    need = await open_need(app, mission_id)
    assert need.kind == "feature_failed"

    await answer(app, client, need, "skip")

    assert (await milestone_statuses(app))["m1-model"] == "failed"
    need = await open_need(app, mission_id)  # the mission never ends with nobody asked
    assert need.kind == "milestone_failed"
    assert need.evidence["findings"][0].startswith("[secret-scan, critical] src/todos.js:1: ")
    assert len(await reports(app, mission_id)) == 2


def commit(root: Path, subject: str, files: dict[str, str]) -> str:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return git.commit_all(root, subject)


def scanned(root: Path, *features: tuple[str, ...]) -> list[str]:
    snaps = [FeatureSnap("auth", "Auth", "backend", [], c[-1], commits=c) for c in features]
    return validators.changed_files(validators._milestone_diff(root, snaps))


def test_a_milestone_is_only_its_own_commits(repo: Path) -> None:
    commit(repo, "auth: the user's own old commit", {"old.js": "1\n"})
    first = commit(repo, "auth: Auth", {"src/auth.js": "a\n"})
    second = commit(repo, "page: Page", {"src/page.js": "b\n"})
    redo = commit(repo, "auth: Auth", {"src/auth.js": "a\nb\n"})
    commit(repo, "later: next milestone", {"src/later.js": "c\n"})

    assert scanned(repo, (first, redo), (second,)) == ["src/auth.js", "src/page.js"]
    assert scanned(repo, (first,)) == ["src/auth.js"]
    assert scanned(repo) == []


@pytest.mark.parametrize("setting", ["diff.noprefix=true", "color.ui=always", "diff.external=true"])
def test_the_users_git_settings_and_accents_do_not_change_a_diff(repo: Path, setting: str) -> None:
    subprocess.run(["git", "config", *setting.split("=")], cwd=repo, check=True)
    one = commit(repo, "a: A", {"src/café.js": "eval(x)\n"})
    two = commit(repo, "a: A", {"src/café.js": "eval(y)\n"})
    for diff in (git.commit_diff(repo, one), git.changes_diff(repo, [one, two])):
        assert "+++ b/src/café.js\n" in diff and "\n+eval(" in diff


def test_a_lock_file_does_not_hide_the_code_from_a_reviewer() -> None:
    def part(name: str, lines: int) -> str:
        return f"diff --git a/{name} b/{name}\n@@ -0,0 +1,{lines} @@\n" + "+x\n" * lines

    diff = part("package-lock.json", validators.MAX_DIFF_CHARS) + part("src/login.js", 3)
    shown: Any = validators._shown(diff)
    assert shown.startswith("diff --git a/src/login.js") and "truncated" in shown
    assert validators._shown(part("a.js", 2)) == part("a.js", 2)


async def test_the_security_reviewer_is_told_the_criteria_only_it_can_check(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    async def review(vc: Any, *, prompt: str, **_: Any) -> Any:
        asked.append(prompt)
        return [], True

    async def notes(_: Any) -> str:
        return ""

    monkeypatch.setattr(validators, "_review", review)
    monkeypatch.setattr(validators, "_notes", notes)
    sha = commit(repo, "auth: Auth", {"src/auth.js": "a\n"})
    criteria = [
        {
            "id": "VC-1",
            "text": "Passwords are never stored in plain text",
            "how": "security review",
        },
        {"id": "VC-2", "text": "Login works", "how": "unit test"},
    ]
    vc: Any = SimpleNamespace(worktree=repo, criteria=criteria, variant=None)
    await validators.run_security(vc, "m1", [FeatureSnap("auth", "Auth", "backend", [], sha)])
    assert "VC-1: Passwords are never stored in plain text" in asked[0]
    assert "VC-2" not in asked[0]


@needs_docker
async def test_a_security_criterion_about_the_whole_app_reaches_the_reviewer(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    prompts: list[str] = []
    play = Validators(Script())

    def model(request: Any) -> Any:
        prompts.extend(m.content or "" for m in request.messages)
        return play(request)

    use_adapter(app, ScriptedAdapter(model))
    plan = plan_with_validators(["security"])
    text = "No password is stored in plain text"
    plan["validation_contract"] = [{"id": "VC-1", "text": text, "how": "security review"}]
    mission = await new_mission(client, repo, plan)
    await approve(client, mission)
    await finish(app)
    assert any("for security problems" in p and f"VC-1: {text}" in p for p in prompts)
