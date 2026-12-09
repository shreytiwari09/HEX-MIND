"""What the project itself tells the agents: the instructions in its `AGENTS.md` (or, if there is
none, `CLAUDE.md`) at the project root (PRD D91).

The text is the project owner's guidance, but it is still file content: it is cut to a fixed size
and passed through the same injection marking as every other project text an agent reads. Every
agent prompt (builders, the PM's scoping, the validators, the chat planner, coder and reviewer)
adds `project_instructions(root)` once.

Reads from the disk, so async code calls it through `run_in_threadpool`.

H.E.X's own memory of the project (D91 part 2, `app/memory_notes.py` writes it) is a second block
of the same kind: `project_memory_block(entries)` renders it (newest first, whole lines only, at
most `MAX_MEMORY_CHARS`, marked like any untrusted text), `load_project_memory` and
`project_memory_for_run` read it from the database in one short session, and `join_notes` puts it
next to the project instructions in the one `instructions` string the prompt builders take.
"""

import logging
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.context.redact import redact
from app.db.models import ProjectMemory, Run
from app.guardrails.injection import mark
from app.workspace.paths import PathViolation, resolve_in_workspace

logger = logging.getLogger(__name__)

# Looked for in this order; the first one that is a regular file inside the project is used.
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md")
MAX_INSTRUCTION_CHARS = 8_000
CUT_MARKER = "[…cut]"
# What agents see of the project memory: the block, header included, never more than this.
MAX_MEMORY_CHARS = 2_500
MEMORY_HEADER = (
    "Project memory (H.E.X's own notes on this project, written from what happened in earlier "
    "missions; the user can edit them):"
)
_MEMORY_ROWS = 250  # more rows than can ever fit in the cap (a line is at least 10 characters)


def project_instructions(root: Path) -> str:
    """A labelled block with the project's own instructions, or "" when it has none.

    Only a regular file whose real path is inside `root` counts: a link that points outside the
    project is not followed (the same path guard the agents' file tools use)."""
    for name in INSTRUCTION_FILES:
        text = _read(root, name)
        if text is None:
            continue
        text = text.strip()
        if not text:
            continue
        if len(text) > MAX_INSTRUCTION_CHARS:
            text = text[:MAX_INSTRUCTION_CHARS].rstrip() + f"\n{CUT_MARKER}"
        return f"Project instructions (from {name}):\n{mark(text, f'file {name}')}"
    return ""


def _read(root: Path, name: str) -> str | None:
    try:
        path = resolve_in_workspace(root, name)
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            raw = handle.read(MAX_INSTRUCTION_CHARS * 4 + 4)  # enough for the cap in any text
    except (OSError, PathViolation):
        return None
    return raw.decode("utf-8", errors="replace")


def project_memory_block(entries: Iterable[Any]) -> str:
    """The project memory as a labelled block, or "" when there is nothing to show.

    `entries` (anything with `kind` and `text`) is taken newest first; entries are added until the
    next one would pass `MAX_MEMORY_CHARS`, so an entry is never cut in the middle and the oldest
    are the ones left out. The block is passed through the injection marking as one text (a note
    the user wrote, or an answer they gave, is still data to the agent)."""
    lines: list[str] = []
    used = len(MEMORY_HEADER)
    for entry in entries:
        line = f"- [{entry.kind}] {redact(' '.join(str(entry.text).split()))}"
        if used + 1 + len(line) > MAX_MEMORY_CHARS:
            break
        lines.append(line)
        used += 1 + len(line)
    if not lines:
        return ""
    return f"{MEMORY_HEADER}\n{mark(chr(10).join(lines), 'project memory')}"


async def load_project_memory(session: AsyncSession, project_id: uuid.UUID) -> str:
    """The project's memory block, read in the caller's (short) session."""
    rows = await session.scalars(
        select(ProjectMemory)
        .where(ProjectMemory.project_id == project_id)
        .order_by(ProjectMemory.created_at.desc(), ProjectMemory.id)
        .limit(_MEMORY_ROWS)
    )
    return project_memory_block(rows)


async def project_memory_for_run(
    sessionmaker: async_sessionmaker[AsyncSession], run_id: uuid.UUID
) -> str:
    """The memory block of the project a run belongs to, in its own short session (call it with no
    other session open). A memory that cannot be read is left out: it must never stop a run."""
    try:
        async with sessionmaker() as session:
            project_id = await session.scalar(select(Run.project_id).where(Run.id == run_id))
            return await load_project_memory(session, project_id) if project_id else ""
    except Exception:
        logger.exception("could not read the project memory for run %s", run_id)
        return ""


def join_notes(*blocks: str) -> str:
    """The non-empty blocks, one blank line apart (the project's instructions, then its memory)."""
    return "\n\n".join(b for b in blocks if b)
