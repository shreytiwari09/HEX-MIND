"""Keeps QA's acceptance tests as QA wrote them while generated code runs (PRD §8.5).

The path guard stops an agent's file tools from editing `tests/acceptance`, but a check runs the
project's own code with the worktree mounted. The folder is mounted read-only (see
`runner.docker_command`), and because a parent folder can still be renamed and replaced from
inside the container, it is also compared after every check and put back.

Nothing here follows a link or opens anything but a regular file: the container may have left a
link that points at the user's files, or a pipe that would block the read.
"""

import os
import shutil
from pathlib import Path

ACCEPTANCE_TESTS = "tests/acceptance"
_CACHE = "__pycache__"  # an interpreter's: removed, never compared

# Path inside the folder -> (kind, content or link target).
Snapshot = dict[str, tuple[str, bytes]]


def is_plain_folder(worktree: Path) -> bool:
    """The folder exists and neither it nor `tests/` is a link."""
    folder = worktree / ACCEPTANCE_TESTS
    return not folder.parent.is_symlink() and not folder.is_symlink() and folder.is_dir()


def snapshot(worktree: Path) -> Snapshot | None:
    """What the folder holds now ({} when there is none), or None when it is reached through a
    link."""
    folder = worktree / ACCEPTANCE_TESTS
    if folder.parent.is_symlink() or folder.is_symlink():
        return None
    found: Snapshot = {}
    for directory, folders, files in os.walk(folder):  # does not descend into links
        linked = [name for name in folders if Path(directory, name).is_symlink()]
        folders[:] = [name for name in folders if name != _CACHE]
        for name in files + [name for name in linked if name != _CACHE]:
            path = Path(directory, name)
            key = path.relative_to(folder).as_posix()
            if path.is_symlink():
                found[key] = ("link", os.fsencode(os.readlink(path)))
            elif path.is_file():
                found[key] = ("file", path.read_bytes())
            else:
                found[key] = ("other", b"")
    return found


def drop_caches(worktree: Path) -> None:
    """Compiled files in the folder would be run in place of the tests they claim to be."""
    if not is_plain_folder(worktree):
        return
    for directory, folders, _ in os.walk(worktree / ACCEPTANCE_TESTS):
        if _CACHE in folders:
            _remove(Path(directory, _CACHE))
            folders.remove(_CACHE)


def unlock(worktree: Path) -> None:
    """Give ourselves back access to the folder: code in the container can take it away, which
    would stop the comparison and the restore."""
    folder = worktree / ACCEPTANCE_TESTS
    for path in (folder.parent, folder):  # the parent first: it decides what can be seen
        if path.is_symlink() or not path.is_dir():
            return
        _allow(path, 0o700)
    for directory, folders, files in os.walk(folder):  # top down: opened before it is entered
        for names, mode in ((folders, 0o700), (files, 0o600)):
            for name in names:
                path = Path(directory, name)
                if not path.is_symlink():
                    _allow(path, mode)


def restore(worktree: Path, before: Snapshot) -> None:
    """Put the folder back to `before`, replacing whatever is there now.

    A real folder is emptied, not removed: Docker Desktop releases a mount a moment after the
    container exits, and until then macOS refuses to remove the folder it was mounted from."""
    folder = worktree / ACCEPTANCE_TESTS
    tests = folder.parent
    if tests.is_symlink() or not tests.is_dir():
        _remove(tests)
    if folder.is_dir() and not folder.is_symlink():
        for child in folder.iterdir():
            _remove(child)
    else:
        _remove(folder)
    for key, (kind, content) in before.items():
        path = folder / key
        path.parent.mkdir(parents=True, exist_ok=True)
        if kind == "file":
            path.write_bytes(content)
        elif kind == "link":
            path.symlink_to(os.fsdecode(content))


def _allow(path: Path, bits: int) -> None:
    mode = path.lstat().st_mode
    if mode & bits != bits:
        path.chmod(mode | bits)


def _remove(path: Path) -> None:
    """Remove whatever is at `path`: a real folder with its content, or a file, link or pipe."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)
