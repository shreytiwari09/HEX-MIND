"""What the project itself tells the agents: the instructions in its `AGENTS.md` (or, if there is
none, `CLAUDE.md`) at the project root (PRD D91).

The text is the project owner's guidance, but it is still file content: it is cut to a fixed size
and passed through the same injection marking as every other project text an agent reads. Every
agent prompt (builders, the PM's scoping, the validators, the chat planner, coder and reviewer)
adds `project_instructions(root)` once.

Reads from the disk, so async code calls it through `run_in_threadpool`.

Seam for the project memory block (D91 part 3): a `project_memory(...)` helper that returns a
labelled block in the same way belongs here, and the prompts add it next to the instructions.
"""

from pathlib import Path

from app.guardrails.injection import mark
from app.workspace.paths import PathViolation, resolve_in_workspace

# Looked for in this order; the first one that is a regular file inside the project is used.
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md")
MAX_INSTRUCTION_CHARS = 8_000
CUT_MARKER = "[…cut]"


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
