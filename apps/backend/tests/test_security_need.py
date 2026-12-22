"""Who decides whether the security reviewer runs: the facts the PM reports about the app, and
ordinary code (`missions/security_need.py`), never the PM's own list of validators."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.missions.models import Exposure, MissionPlan
from app.missions.security_need import place_security, security_note, security_reasons
from tests.conftest import ScriptedAdapter, use_adapter
from tests.test_mission_runner import PLAN
from tests.test_scoping import PM, asking, planning, start

PRIVATE = {"audience": "just me", "logins": False, "personal_data": False, "payments": False}


def plan(
    *milestones: tuple[list[str], list[str]],
    exposure: dict[str, Any] | None,
    review: tuple[str | None, ...] = (),
) -> MissionPlan:
    """Each milestone is (the personas of its features, its validators). `review` names the
    features with a criterion checked by a security review."""
    return MissionPlan.model_validate(
        {
            "title": "An app",
            "exposure": exposure,
            "milestones": [
                {
                    "id": f"m{m}",
                    "title": f"Milestone {m}",
                    "validators": validators,
                    "features": [
                        {
                            "id": f"m{m}-f{f}",
                            "title": "A feature",
                            "persona": persona,
                            "expected_behavior": ["it works"],
                        }
                        for f, persona in enumerate(personas)
                    ],
                }
                for m, (personas, validators) in enumerate(milestones, start=1)
            ],
            "validation_contract": [
                {"id": f"VC-{n}", "text": "It is safe", "how": "security review", "feature": f}
                for n, f in enumerate(review, start=1)
            ],
        }
    )


def secured(p: MissionPlan) -> list[str]:
    return [m.id for m in p.milestones if "security" in m.validators]


@pytest.mark.parametrize(
    ("change", "needed"),
    [
        ({}, False),
        ({"audience": "a few people"}, False),
        ({"audience": "public"}, True),
        ({"audience": "unknown"}, True),
        ({"logins": True}, True),
        ({"personal_data": True}, True),
        ({"payments": True}, True),
        ({"logins": None}, True),
        ({"personal_data": None}, True),
        ({"payments": None}, True),
    ],
)
def test_only_an_app_known_to_be_harmless_goes_without_security(
    change: dict[str, Any], needed: bool
) -> None:
    assert bool(security_reasons(Exposure.model_validate({**PRIVATE, **change}))) is needed


def test_facts_the_pm_left_out_count_as_unknown() -> None:
    assert security_reasons(Exposure())
    assert security_reasons(None)
    placed = place_security(plan((["backend"], ["code-reviewer"]), exposure=None))
    assert secured(placed) == ["m1"] and placed.exposure == Exposure()


def test_the_pms_own_choice_of_security_is_replaced_by_the_rule() -> None:
    calculator = plan((["frontend"], ["security", "code-reviewer"]), exposure=PRIVATE)
    assert place_security(calculator).milestones[0].validators == ["code-reviewer"]
    shop = plan(
        (["backend"], ["code-reviewer", "security"]),
        (["frontend"], ["qa"]),
        exposure={**PRIVATE, "payments": True},
    )
    assert [m.validators for m in place_security(shop).milestones] == [
        ["code-reviewer", "security"],
        ["qa", "security"],
    ]


def test_security_skips_the_opening_scaffold_and_design_only_milestones() -> None:
    public = {**PRIVATE, "audience": "public"}
    app = plan(
        (["devops"], []),
        (["designer"], []),
        (["designer", "frontend"], []),
        (["devops"], []),  # later devops work is deployment and configuration
        exposure=public,
    )
    assert secured(place_security(app)) == ["m3", "m4"]
    # An app that needs the reviewer always gets it somewhere.
    assert secured(place_security(plan((["devops"], []), exposure=public))) == ["m1"]


def test_security_lands_on_the_real_work_even_when_devops_did_it_first() -> None:
    public = {**PRIVATE, "audience": "public", "payments": True}
    app = plan((["devops", "devops"], []), (["designer"], []), exposure=public)
    assert secured(place_security(app)) == ["m1"]
    only_design = plan((["designer"], []), (["designer"], []), exposure=public)
    assert secured(place_security(only_design)) == ["m2"]


def test_a_security_criterion_brings_the_reviewer_to_the_milestone_that_holds_it() -> None:
    work: list[tuple[list[str], list[str]]] = [
        (["devops"], []),
        (["backend"], []),
        (["frontend"], []),
    ]
    placed = place_security(plan(*work, exposure=PRIVATE, review=("m2-f0",)))
    assert secured(placed) == ["m2"]
    assert security_note(placed) == "Security reviewer included: VC-1 needs a security review."
    # On top of the milestones the facts give it, a scaffold included.
    public = {**PRIVATE, "audience": "public"}
    assert secured(place_security(plan(*work, exposure=public, review=("m1-f0",)))) == [
        "m1",
        "m2",
        "m3",
    ]
    # A criterion about no feature in particular is about the whole app.
    assert secured(place_security(plan(*work, exposure=PRIVATE, review=(None,)))) == ["m2", "m3"]


def test_the_note_names_the_security_criteria_nobody_will_check() -> None:
    work: list[tuple[list[str], list[str]]] = [(["backend"], []), (["frontend"], ["security"])]
    some = security_note(plan(*work, exposure=PRIVATE, review=("m1-f0", "m2-f0")))
    assert some is not None and some.startswith("Security reviewer included: ")
    assert some.endswith(" Without it on their milestone, these criteria go unchecked: VC-1.")
    none = security_note(plan((["backend"], []), exposure=PRIVATE, review=("m1-f0", None)))
    assert none is not None and "left out, although VC-1, VC-2 need a security review" in none
    assert "go unchecked: VC-1, VC-2." in none


def test_a_request_for_a_security_review_is_a_reason() -> None:
    asked = place_security(plan((["backend"], []), exposure={**PRIVATE, "requested": True}))
    assert secured(asked) == ["m1"]
    assert security_note(asked) == "Security reviewer included: you asked for a security review."
    # A later plan that does not say keeps it; one that says the user took it back does not.
    silent = place_security(plan((["backend"], []), exposure=PRIVATE), asked)
    assert secured(silent) == ["m1"]
    back = place_security(plan((["backend"], []), exposure={**PRIVATE, "requested": False}), silent)
    assert secured(back) == []


@pytest.mark.parametrize(
    ("said", "listed", "kept"),
    [
        ("Please add the security reviewer too", True, True),
        ("Run a Security check on it", True, True),
        ("Please add the security reviewer too", False, False),  # the PM took it back since
        ("A calculator", True, False),  # an earlier live run: the PM's own idea
        ("A viewer for my security camera", True, False),
    ],
)
def test_security_the_pm_lists_stays_when_the_users_own_words_asked_for_it(
    said: str, listed: bool, kept: bool
) -> None:
    app = plan((["backend"], ["security"] if listed else []), exposure=PRIVATE)
    assert bool(secured(place_security(app, said=[said]))) is kept


def test_a_drop_between_two_plans_is_said_in_the_note() -> None:
    public = {**PRIVATE, "audience": "public", "logins": True}
    first = place_security(plan((["backend"], []), exposure=public))
    second = place_security(plan((["backend"], []), exposure=PRIVATE), first)
    third = place_security(plan((["backend"], []), exposure=PRIVATE), second)
    for later in (second, third):
        note = security_note(later)
        assert note is not None and note.startswith("Security reviewer left out: ")
        assert (
            "An earlier plan had these reasons for it: the app is public, it handles logins."
            in note
        )
    # Nothing to say when the reviewer is there, and a reason that still holds is not an old one.
    assert "earlier" not in (security_note(first) or "")
    back = second.model_copy(
        update={"exposure": Exposure(audience="public", earlier=["the app is public"])}
    )
    assert "earlier" not in (security_note(back) or "")


@pytest.mark.parametrize(
    ("field", "value", "read"),
    [
        ("audience", "Public", "public"),
        ("audience", " the public. ", "public"),
        ("audience", "just them", "just me"),
        ("audience", "Just_Me", "just me"),
        ("audience", "A few people", "a few people"),
        ("audience", "private", "unknown"),  # just me, or a company? not known
        ("audience", "not public", "unknown"),
        ("audience", None, "unknown"),
        ("audience", ["just me"], "unknown"),
        ("logins", "Yes", True),
        ("logins", "true", True),
        ("logins", "No", False),
        ("logins", False, False),
        ("logins", "unknown", None),
        ("logins", "", None),
        ("logins", "none", None),
        ("logins", 0, None),
        ("personal_data", ["name", "email"], None),
        ("personal_data", [], None),
        ("payments", {"stripe": True}, None),
        ("requested", "yes", True),
        ("requested", "?", None),
    ],
)
def test_a_slip_in_the_facts_is_read_as_unknown_never_as_harmless(
    field: str, value: Any, read: Any
) -> None:
    assert getattr(Exposure.model_validate({**PRIVATE, field: value}), field) == read


@pytest.mark.parametrize("facts", ["public", [], 3])
def test_facts_that_are_not_an_object_are_all_unknown(facts: Any) -> None:
    assert plan((["backend"], []), exposure=facts).exposure == Exposure()


def test_the_model_cannot_fill_in_or_see_what_the_app_records() -> None:
    assert "earlier" not in Exposure.model_json_schema()["properties"]
    lied = plan((["backend"], []), exposure={**PRIVATE, "earlier": "junk"})
    assert lied.exposure is not None and lied.exposure.earlier == []
    lied = plan((["backend"], []), exposure={**PRIVATE, "earlier": ["it is fine"]})
    placed = place_security(lied)
    assert placed.exposure is not None and placed.exposure.earlier == []


def test_the_note_describes_the_plan_as_it_stands() -> None:
    out = security_note(plan((["backend"], []), exposure=PRIVATE))
    assert out is not None and out.startswith("Security reviewer left out: ")
    assert "just you" in out and "still scanned for leaked secrets" in out
    few = security_note(plan((["backend"], []), exposure={**PRIVATE, "audience": "a few people"}))
    assert few is not None and "a few people" in few

    public = {**PRIVATE, "audience": "public"}
    included = security_note(plan((["backend"], ["security"]), exposure=public))
    assert included == "Security reviewer included: the app is public."
    removed = security_note(plan((["backend"], []), exposure=public))
    assert removed is not None and "left out, although the app is public" in removed
    added = security_note(plan((["backend"], ["security"]), exposure=PRIVATE))
    assert added == "Security reviewer included in this plan."
    # A plan from before these facts existed says nothing about them.
    assert security_note(plan((["backend"], []), exposure=None)) is None


# ---------- through the scoping chat ----------


def pm_plan(**extra: Any) -> dict[str, Any]:
    return {**json.loads(json.dumps(PLAN)), **extra}


def validators_of(session: dict[str, Any]) -> list[list[str]]:
    return [m["validators"] for m in session["plan"]["milestones"]]


async def test_the_rule_runs_on_the_pms_plan_and_a_saved_edit_wins(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    use_adapter(app, ScriptedAdapter(PM(planning(pm_plan(exposure=PRIVATE)))))
    session = await start(client, repo)
    assert validators_of(session) == [[], []]
    assert session["security_note"].startswith("Security reviewer left out: ")

    edited = session["plan"]
    edited["milestones"][1]["validators"] = ["security"]
    url = f"/api/scoping/{session['id']}"
    saved = (await client.put(f"{url}/plan", json={"plan": edited, "prd": "# x"})).json()
    assert validators_of(saved) == [[], ["security"]]
    assert saved["security_note"] == (
        "Security reviewer included: you asked for a security review."
    )
    mission = (await client.post(f"{url}/mission")).json()
    assert [m["validators"] for m in mission["milestones"]] == [[], ["security"]]


async def test_a_pm_that_does_not_say_gets_the_reviewer_and_the_user_can_remove_it(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    use_adapter(app, ScriptedAdapter(PM(planning(pm_plan()))))
    session = await start(client, repo)
    assert validators_of(session) == [["security"], ["security"]]
    assert "not known" in session["security_note"]

    edited = session["plan"]
    for milestone in edited["milestones"]:
        milestone["validators"] = []
    url = f"/api/scoping/{session['id']}"
    saved = (await client.put(f"{url}/plan", json={"plan": edited, "prd": "# x"})).json()
    assert validators_of(saved) == [[], []] and "left out, although" in saved["security_note"]
    mission = (await client.post(f"{url}/mission")).json()
    assert [m["validators"] for m in mission["milestones"]] == [[], []]


async def test_a_plan_without_the_new_facts_is_left_as_it_is(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    use_adapter(app, ScriptedAdapter(PM(asking("Who uses it?"))))
    session = await start(client, repo)
    assert session["security_note"] is None  # no plan yet
    written = pm_plan()
    written["milestones"][0]["validators"] = ["code-reviewer"]
    saved = await client.put(f"/api/scoping/{session['id']}/plan", json={"plan": written})
    assert validators_of(saved.json()) == [["code-reviewer"], []]
    assert saved.json()["security_note"] is None

    body = {"project_id": session["project_id"], "idea": "A todo app", "plan": written}
    mission = (await client.post("/api/missions", json=body)).json()
    assert [m["validators"] for m in mission["milestones"]] == [["code-reviewer"], []]


async def test_the_pm_asks_for_the_facts_in_its_usual_questions_and_leaves_security_to_the_app(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    from app.missions.scoping import EXAMPLE

    pm = PM(asking("Who uses it?"))
    use_adapter(app, ScriptedAdapter(pm))
    await start(client, repo)

    prompt = pm.prompts[0]
    assert "just them, a few people or the public" in prompt
    assert "logins, personal data or payments" in prompt and "up to 4 short" in prompt
    assert "Do not list security" in prompt
    assert "user input, files or the network" not in prompt  # it put security on calculators
    example = MissionPlan.model_validate(EXAMPLE["plan"])
    assert secured(example) == []
    # Copied as it is, the example must not switch the reviewer off.
    assert example.exposure is not None and security_reasons(example.exposure)


PUBLIC = {"audience": "public", "logins": True, "personal_data": True, "payments": False}


async def say(client: httpx.AsyncClient, session: dict[str, Any], content: str) -> dict[str, Any]:
    url = f"/api/scoping/{session['id']}/messages"
    return (await client.post(url, json={"content": content})).json()


async def test_a_security_review_the_user_asks_for_in_the_chat_is_never_taken_out(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    listed = pm_plan(exposure=PRIVATE)
    for milestone in listed["milestones"]:
        milestone["validators"] = ["code-reviewer", "security"]
    pm = PM(planning(pm_plan(exposure=PRIVATE)), planning(listed), planning(pm_plan()))
    use_adapter(app, ScriptedAdapter(pm))
    session = await start(client, repo)

    session = await say(client, session, "Please add the security reviewer too")

    assert validators_of(session) == [["code-reviewer", "security"]] * 2
    assert "you asked for a security review" in session["security_note"]
    prompt = pm.prompts[0]
    assert "requested" in prompt and "asked for a security review" in prompt


async def test_the_pm_sees_its_plan_and_facts_again_and_a_flip_is_shown_to_the_user(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    first = pm_plan(exposure=PUBLIC)
    first["validation_contract"] = [
        {"id": "VC-1", "text": "addTodo trims titles", "how": "unit test", "feature": "todo-model"}
    ]
    first["milestones"][1]["validators"] = ["qa"]
    pm = PM(planning(first), planning(pm_plan(exposure=PRIVATE)))
    use_adapter(app, ScriptedAdapter(pm))
    session = await start(client, repo)
    assert "Your current plan" not in pm.prompts[0]

    session = await say(client, session, "Make the header blue")

    prompt = pm.prompts[1]
    current = prompt[prompt.index("Your current plan") : prompt.index("How to plan:")]
    assert '"audience": "public"' in current and '"logins": true' in current
    assert "earlier" not in current
    assert "todo-model" in current and "checked by: qa)" in current and "VC-1" in current
    assert "Keep every fact" in current
    # The code cannot know whether the user took a fact back, so the drop is said out loud.
    assert validators_of(session)[0] == []
    assert (
        "the app is public, it handles logins, it handles personal data"
        in (session["security_note"])
    )


async def test_security_added_by_hand_survives_the_next_answer_of_the_pm(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    use_adapter(app, ScriptedAdapter(PM(planning(pm_plan(exposure=PRIVATE)))))
    session = await start(client, repo)
    url = f"/api/scoping/{session['id']}/plan"
    edited = session["plan"]
    edited["milestones"][1]["validators"] = ["security"]
    await client.put(url, json={"plan": edited, "prd": "# x"})

    session = await say(client, session, "Rename it to Notes")
    assert any("security" in v for v in validators_of(session))

    # Taking it out by hand takes the request back.
    edited = session["plan"]
    for milestone in edited["milestones"]:
        milestone["validators"] = []
    saved = (await client.put(url, json={"plan": edited, "prd": "# x"})).json()
    assert "although" not in saved["security_note"]
    session = await say(client, session, "Rename it back")
    assert validators_of(session) == [[], []]


async def test_a_slip_in_the_facts_does_not_cost_the_pms_whole_answer(
    app: FastAPI, client: httpx.AsyncClient, repo: Path
) -> None:
    slip = {"audience": "Private", "logins": "unknown", "personal_data": [], "payments": ""}
    pm = PM(planning(pm_plan(exposure=slip)))
    use_adapter(app, ScriptedAdapter(pm))

    session = await start(client, repo)

    assert session["error"] is None and len(pm.prompts) == 1  # no repair either
    assert all("security" in v for v in validators_of(session))
    assert session["plan"]["exposure"]["audience"] == "unknown"
