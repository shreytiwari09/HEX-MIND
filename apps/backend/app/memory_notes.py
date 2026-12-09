"""What H.E.X writes into a project's memory when a mission ends (PRD D91, part 2).

Written from recorded facts only, with no model call:

  * a `decision` for each answer the user gave to the PM's scoping questions (the question and the
    answer, as they were said);
  * a `lesson` for each feature that was turned down and later reached `done`: why the last
    rejected attempt failed, from the `attempt_rejected` event (an outage is not the agent's
    fault, so it teaches nothing and is skipped).

Each entry is at most `MEMORY_TEXT_MAX` characters and is skipped when the project already has
the same kind and text (ignoring case and spacing). The reads happen in one short session, the
text is worked out with no session open, and the write is one short session.
"""

import logging
import uuid
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from app.db.models import MEMORY_TEXT_MAX, AgentEvent, Mission, ProjectMemory, ScopingSession
from app.events.log import EventType

if TYPE_CHECKING:
    from app.orchestration.services import Services

logger = logging.getLogger(__name__)

ELLIPSIS = "…"
MIN_QUESTION_CHARS = 40  # a question is cut to this much before the answer is


def _flat(text: str) -> str:
    return " ".join(str(text).split())


def _fit(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(limit - 1, 0)].rstrip() + ELLIPSIS


def decision_text(question: str, answer: str) -> str:
    """`Q: <question> → A: <answer>` in at most `MEMORY_TEXT_MAX` characters. The question is
    shortened first (never below `MIN_QUESTION_CHARS`); then, if need be, the answer."""
    q, a = _flat(question), _flat(answer)
    overhead = len("Q:  → A: ")
    room = MEMORY_TEXT_MAX - overhead
    if len(q) + len(a) > room:
        q = _fit(q, max(room - len(a), MIN_QUESTION_CHARS))
        a = _fit(a, room - len(q))
    return f"Q: {q} → A: {a}"


def decisions_from_scoping(messages: Sequence[dict[str, Any]]) -> list[str]:
    """One decision per user message that directly answers PM questions. A user message that
    follows a plan (a change request) or comes first is not an answer to a question."""
    out: list[str] = []
    previous: dict[str, Any] | None = None
    for message in messages:
        if message.get("role") == "user" and previous is not None:
            questions = [_flat(q) for q in previous.get("questions") or [] if _flat(q)]
            answer = _flat(message.get("content") or "")
            if questions and answer:
                out.append(decision_text(" ".join(questions), answer))
        previous = message
    return out


def lessons_from_events(events: Sequence[Any]) -> list[str]:
    """One lesson per feature whose last status is `done` and that had a counted rejection
    before: the feature, why that attempt was turned down, and the first line of what the next
    attempt was told. `events` are the run's events in order."""
    last_status: dict[str, str] = {}
    rejection: dict[str, tuple[str, str | None]] = {}  # the latest counted rejection so far
    lesson_for: dict[str, tuple[str, str | None]] = {}
    for event in events:
        payload = event.payload
        key = payload.get("feature_id")
        if not key:
            continue
        if event.type == EventType.ATTEMPT_REJECTED.value:
            if payload.get("counted", True):
                rejection[key] = (_flat(payload.get("detail") or ""), payload.get("feedback"))
        elif event.type == EventType.FEATURE_STATUS_CHANGED.value:
            last_status[key] = payload.get("status", "")
            if payload.get("status") == "done" and key in rejection:
                lesson_for[key] = rejection[key]  # the rejection this success followed
    out: list[str] = []
    for key, (detail, feedback) in lesson_for.items():
        if last_status.get(key) != "done":
            continue
        first = next((_flat(x) for x in (feedback or "").splitlines() if x.strip()), "")
        head = f"{key}: {detail}" if detail else f"{key}:"
        if first:
            head = _fit(head, MEMORY_TEXT_MAX - 3 - MIN_QUESTION_CHARS)
            out.append(_fit(f"{head} — {first}", MEMORY_TEXT_MAX))
        else:
            out.append(_fit(head, MEMORY_TEXT_MAX))
    return out


def _same(text: str) -> str:
    return _flat(text).casefold()


async def record_mission_memory(services: "Services", mission_id: uuid.UUID) -> int:
    """Write the mission's decisions and lessons into its project's memory; returns how many
    entries were added. Call it with no session open."""
    async with services.sessionmaker() as session:
        mission = await session.get(Mission, mission_id)
        if mission is None:
            return 0
        scoping = await session.scalar(
            select(ScopingSession).where(ScopingSession.mission_id == mission_id)
        )
        messages = list(scoping.messages) if scoping is not None else []
        events = list(
            await session.scalars(
                select(AgentEvent)
                .where(
                    AgentEvent.run_id == mission.run_id,
                    AgentEvent.type.in_(
                        [
                            EventType.ATTEMPT_REJECTED.value,
                            EventType.FEATURE_STATUS_CHANGED.value,
                        ]
                    ),
                )
                .order_by(AgentEvent.seq)
            )
        )
        project_id, run_id = mission.project_id, mission.run_id

    wanted = [("decision", t) for t in decisions_from_scoping(messages)]
    wanted += [("lesson", t) for t in lessons_from_events(events)]
    if not wanted:
        return 0

    added = 0
    async with services.sessionmaker.begin() as session:
        # Checked inside the write transaction, so two missions ending together cannot both add it.
        known = {
            (kind, _same(text))
            for kind, text in await session.execute(
                select(ProjectMemory.kind, ProjectMemory.text).where(
                    ProjectMemory.project_id == project_id
                )
            )
        }
        for kind, text in wanted:
            if (kind, _same(text)) in known:
                continue
            known.add((kind, _same(text)))
            session.add(
                ProjectMemory(
                    project_id=project_id,
                    kind=kind,
                    text=text,
                    source_mission_id=mission_id,
                    source_run_id=run_id,
                )
            )
            added += 1
    return added
