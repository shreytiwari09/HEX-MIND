"""Is what a reviewer cites really there? Plain code, no model (PRD §8.5).

A reviewer's finding may block a milestone only with evidence this module can verify: a check that
failed in this round, or a line of the diff the reviewer was shown. This proves the citation, not
the opinion: a complaint about a real line can still be wrong."""

import re
from dataclasses import dataclass

from app.agents.roles import Citation

LINE_TOLERANCE = 3  # models miscount lines; a quote may be anywhere in the file
MIN_QUOTE = 4  # a shorter quote, like `}`, is found in any file
TRUNCATED = "… (diff truncated)"  # the last line of a diff that was cut
_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True)
class ShownLine:
    number: int  # in the new file; for a removed line, where it was
    kind: str  # "+", "-" or " "
    text: str  # squashed, see `_squash`


@dataclass(frozen=True)
class Proof:
    ok: bool
    text: str  # what was verified, or why nothing was
    file: str | None = None
    line: int | None = None


def shown_lines(diff: str) -> dict[str, list[ShownLine]]:
    """The lines a unified diff shows, per file; none for an empty or binary file. Hunk sizes tell
    a removed `-- x` from a header."""
    files: dict[str, list[ShownLine]] = {}
    path, number, old_left, new_left = "", 0, 0, 0
    for line in diff.split("\n"):
        kind = line[:1] or " "
        if (old_left > 0 or new_left > 0) and kind in "+- ":
            files.setdefault(path, []).append(ShownLine(number, kind, _squash(line[1:])))
            old_left -= kind != "+"
            new_left -= kind != "-"
            number += kind != "-"
        elif line.startswith("diff --git a/"):  # "a/<path> b/<path>": the same path twice
            path = line[13 : 13 + (len(line) - 16) // 2]
            files[path] = []
        elif match := _HUNK.match(line):
            old_left, new_left = int(match[1] or 1), int(match[3] or 1)
            number = int(match[2])
        elif line.startswith(("--- ", "+++ ")) and not line.endswith("/dev/null"):
            path = line[4:].rstrip("\t")[2:]  # without a/ or b/
    if diff.endswith(TRUNCATED) and not files.get(path, True):
        del files[path]  # cut before its lines: nothing is known about it
    return files


def verify(cited: Citation, diff: str, failed: frozenset[str]) -> Proof:
    """Check one citation against this round's failed checks and the diff the reviewer saw."""
    check = (cited.check or "").replace("`", "").strip().lower().removesuffix(" check")
    if check in failed:
        return Proof(True, f"Verified: the `{check}` check failed in this round.")
    if not diff.strip():
        return Proof(True, "Verified: the change is empty.")
    shown = shown_lines(diff)
    if cited.file:
        return _in_diff(cited, shown)
    if len(_squash(cited.quote or "")) >= MIN_QUOTE:
        proofs = [_in_diff(cited.model_copy(update={"file": f}), {f: x}) for f, x in shown.items()]
        if len(found := [p for p in proofs if p.ok and p.line]) == 1:
            return found[0]
    if check:
        return Proof(False, f"`{check}` did not fail in this round")
    return Proof(False, "it cites no failed check and no line of the diff")


def _in_diff(cited: Citation, files: dict[str, list[ShownLine]]) -> Proof:
    path = _find_file(cited.file or "", files)
    if path is None:
        return Proof(False, f"{cited.file} is not in the diff")
    lines = files[path]
    if not lines:
        return Proof(True, f"Verified: {path} changed, with no lines to show.", path)
    quote = cited.quote or ""
    if len(_squash(quote)) >= MIN_QUOTE and re.search(r"\w", quote):
        found = _find_quote(quote, lines)
        if not found:
            return Proof(False, f"the code it quotes is not in the diff of {path}")
    elif cited.line is None:
        return Proof(False, f"it names {path} but no line of it")
    else:
        found = [x for x in lines if abs(x.number - (cited.line or 0)) <= LINE_TOLERANCE]
        if not found:
            return Proof(False, f"the diff does not show line {cited.line} of {path}")
    claimed = cited.line
    best = found[0] if claimed is None else min(found, key=lambda x: abs(x.number - claimed))
    what = {"+": "an added line", "-": "a removed line", " ": "an unchanged line"}[best.kind]
    return Proof(True, f"Verified: {path}:{best.number} is {what} in the diff.", path, best.number)


def _squash(text: str) -> str:
    """Without whitespace, quote marks and backslashes: models change those when they quote."""
    return re.sub(r"""[\s"'`\\]""", "", text)


def _find_file(cited: str, files: dict[str, list[ShownLine]]) -> str | None:
    name = re.sub(r":\d+(-\d+)?$", "", cited.strip().strip("`"))
    for candidate in (name, name.removeprefix("./"), re.sub(r"^[ab]/", "", name)):
        if candidate in files:
            return candidate
    ends = [path for path in files if path.endswith("/" + name.removeprefix("./"))]
    return ends[0] if len(ends) == 1 else None


def _find_quote(quote: str, lines: list[ShownLine]) -> list[ShownLine]:
    """Where the quote starts, compared squashed: in the new code, the old code, or the diff as it
    was shown. The quote may carry the diff's own +/- markers, and may be cut short with "..."."""
    rows = quote.strip().strip("`").splitlines()
    plain = [re.sub(r"^\s*[+-]", "", r) for r in rows]
    needles = {re.sub(r"(\.{3}|…|;)+$", "", _squash("".join(r))) for r in (rows, plain)}
    found: list[ShownLine] = []
    for kinds in ("+ ", "- ", "+- "):
        side = [x for x in lines if x.kind in kinds]
        text = "".join(x.text for x in side)
        starts = [x for x in side for _ in x.text]  # the line each character belongs to
        for needle in needles:
            at = text.find(needle) if len(needle) >= MIN_QUOTE else -1
            while at >= 0:
                found.append(starts[at])
                at = text.find(needle, at + 1)
    return found
