"""Which milestones of a PM's plan get the security reviewer: decided here from the facts the PM
reports (`Exposure`) and the plan's own criteria, not by the PM. Applied once, to each plan the PM
proposes; the user's edits and hand-written plans are never changed. The secret scan does not
depend on this: it runs on every built milestone."""

import re
from collections.abc import Iterable

from app.missions.models import Exposure, MilestonePlan, MissionPlan

SECURITY = "security"
_HANDLES = (("logins", "logins"), ("personal_data", "personal data"), ("payments", "payments"))
_ASKED = re.compile(r"\bsecurity\W+(review|audit|check|test|scan)", re.IGNORECASE)


def security_reasons(exposure: Exposure | None) -> list[str]:
    """Why the app needs a security review; empty only when everything is known and harmless."""
    exposure = exposure or Exposure()
    reasons = []
    if exposure.requested:
        reasons.append("you asked for a security review")
    if exposure.audience == "public":
        reasons.append("the app is public")
    elif exposure.audience == "unknown":
        reasons.append("it is not known who will use the app")
    for field, words in _HANDLES:
        value = getattr(exposure, field)
        if value is None:
            reasons.append(f"it is not known whether it handles {words}")
        elif value:
            reasons.append(f"it handles {words}")
    return reasons


def _plan_reasons(plan: MissionPlan) -> list[str]:
    """The facts' reasons, and the criteria that only a security review can check."""
    ids = [c.id for c in plan.validation_contract if c.how == "security review"]
    needs = f"{', '.join(ids)} need{'s' if len(ids) == 1 else ''} a security review"
    return security_reasons(plan.exposure) + ([needs] if ids else [])


def _design_only(milestone: MilestonePlan) -> bool:
    return {f.persona for f in milestone.features} == {"designer"}


def _working_milestones(plan: MissionPlan) -> set[int]:
    """Every milestone but an opening scaffold (DevOps only) and design-only work. When that
    leaves none, the opening one held the real work; never nowhere."""
    built = {i for i, m in enumerate(plan.milestones) if not _design_only(m)}
    scaffold = {0} if {f.persona for f in plan.milestones[0].features} == {"devops"} else set()
    return built - scaffold or built or {len(plan.milestones) - 1}


def _with_facts(plan: MissionPlan, previous: MissionPlan | None, said: Iterable[str]) -> Exposure:
    """The plan's facts, with what one answer of the PM can lose: the user's request, and the
    reasons of earlier plans."""
    facts = plan.exposure or Exposure()
    before = previous.exposure if previous else None
    requested = facts.requested
    if requested is None and before:
        requested = before.requested
    # The PM listed it but did not say why: the user's own words decide, not the PM's list.
    if any(SECURITY in m.validators for m in plan.milestones) and any(map(_ASKED.search, said)):
        requested = True
    earlier = [*before.earlier, *_plan_reasons(previous)] if previous and before else []
    return facts.model_copy(
        update={"requested": requested, "earlier": list(dict.fromkeys(earlier))}
    )


def place_security(
    plan: MissionPlan, previous: MissionPlan | None = None, said: Iterable[str] = ()
) -> MissionPlan:
    """The PM's plan with `security` on exactly the milestones the rule gives it. `previous` is
    the plan it replaces, `said` the user's own words in the chat."""
    exposure = _with_facts(plan, previous, said)
    asking = [c.feature for c in plan.validation_contract if c.how == "security review"]
    chosen = {
        i for i, m in enumerate(plan.milestones) if any(f.id in asking for f in m.features)
    }  # the milestones holding a criterion for it
    if security_reasons(exposure) or None in asking:  # None: about no feature in particular
        chosen |= _working_milestones(plan)
    milestones = [
        m.model_copy(
            update={
                "validators": [v for v in m.validators if v != SECURITY]
                + ([SECURITY] if i in chosen else [])
            }
        )
        for i, m in enumerate(plan.milestones)
    ]
    return plan.model_copy(update={"milestones": milestones, "exposure": exposure})


def note_hand_edit(plan: MissionPlan, previous: MissionPlan | None) -> MissionPlan:
    """The user's saved plan, unchanged but for `requested`: adding the reviewer by hand asks for
    it, taking it out everywhere takes that back. So the PM's next plan does not undo it."""

    def secured(p: MissionPlan) -> set[str]:
        return {m.id for m in p.milestones if SECURITY in m.validators}

    if plan.exposure is None or previous is None:
        return plan
    before, after = secured(previous), secured(plan)
    if after - before:
        requested = True
    elif before and not after:
        requested = False
    else:
        return plan
    return plan.model_copy(
        update={"exposure": plan.exposure.model_copy(update={"requested": requested})}
    )


def _unchecked(plan: MissionPlan) -> list[str]:
    """The criteria for a security review whose milestone (any, without a feature) has none."""
    checked = {f.id for m in plan.milestones if SECURITY in m.validators for f in m.features}
    return [
        c.id
        for c in plan.validation_contract
        if c.how == "security review"
        and (c.feature not in checked if c.feature is not None else not checked)
    ]


def security_note(plan: MissionPlan) -> str | None:
    """A short note for the plan review, read from the plan as it stands (so it stays true after
    the user's edits). None when the plan carries no facts to explain it with."""
    if plan.exposure is None:
        return None
    found = _plan_reasons(plan)
    reasons = ", ".join(found)
    unchecked = ""
    if ids := _unchecked(plan):
        unchecked = (
            " Without it on their milestone, these criteria go unchecked: " + ", ".join(ids) + "."
        )
    if any(SECURITY in m.validators for m in plan.milestones):
        included = f"Security reviewer included{': ' + reasons if reasons else ' in this plan'}."
        return included + unchecked
    who = "just you" if plan.exposure.audience == "just me" else plan.exposure.audience
    why = (
        f", although {reasons}"
        if reasons
        else f": only {who} will use the app, and it has no logins, personal data or payments"
    )
    # Whether the user changed the facts or the PM lost them is not known here: say it.
    gone = [r for r in plan.exposure.earlier if r not in found]
    earlier = (
        f" An earlier plan had these reasons for it: {', '.join(gone)}. If they still hold, "
        "tell the PM."
        if gone
        else ""
    )
    return (
        f"Security reviewer left out{why}.{unchecked}{earlier} "
        "Every milestone is still scanned for leaked secrets."
    )
