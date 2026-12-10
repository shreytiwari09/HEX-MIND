"""What the sandbox needs on this computer: Docker running, the allow-listed base images, and
Git (PRD D92). The Welcome screen shows it and offers to download missing images.

Blocking (subprocess), like the rest of the sandbox: call from a thread. The image list is
`Settings.sandbox_images`; `scripts/setup.mjs` keeps its own copy of the default list."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from app.sandbox.runner import docker_available

PULL_TIMEOUT_S = 900
OPEN_TIMEOUT_S = 10


class DockerStartError(Exception):
    """Docker Desktop cannot be started from here. The message is safe to show the user."""


def _platform() -> str:
    return sys.platform


def _windows_docker_exe() -> Path:
    return (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / "Docker"
        / "Docker"
        / "Docker Desktop.exe"
    )


def _mac_app_paths() -> list[Path]:
    return [Path("/Applications/Docker.app"), Path.home() / "Applications" / "Docker.app"]


def docker_status() -> tuple[bool, str | None]:
    """Is the Docker daemon answering? The second value says why not."""
    return docker_available()


def docker_installed() -> bool:
    """Is Docker Desktop (or at least the docker CLI) on this computer, running or not?"""
    if shutil.which("docker") is not None:
        return True
    platform = _platform()
    if platform == "darwin":
        return any(path.exists() for path in _mac_app_paths())
    if platform == "win32":
        return _windows_docker_exe().exists()
    return False


def start_docker_desktop() -> None:
    """Launch Docker Desktop with a fixed command and return at once; it does not wait for the
    daemon. Raises DockerStartError when this computer cannot do it."""
    platform = _platform()
    if platform == "linux":
        raise DockerStartError("Start the Docker service yourself")
    if not docker_installed():
        raise DockerStartError("Docker Desktop is not installed")
    try:
        if platform == "darwin":
            subprocess.run(["open", "-a", "Docker"], capture_output=True, timeout=OPEN_TIMEOUT_S)
        elif platform == "win32":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
            subprocess.Popen([str(_windows_docker_exe())], creationflags=flags, close_fds=True)
        else:
            raise DockerStartError("Start Docker yourself")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DockerStartError(f"Could not start Docker Desktop: {str(exc)[:200]}") from exc


def git_installed() -> bool:
    if shutil.which("git") is None:
        return False
    try:
        return subprocess.run(["git", "--version"], capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def image_present(image: str) -> bool:
    try:
        return (
            subprocess.run(
                ["docker", "image", "inspect", image], capture_output=True, timeout=30
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def pull_image(image: str) -> None:
    """Download one image. Raises OSError with a short message when it fails."""
    try:
        result = subprocess.run(
            ["docker", "pull", "-q", image],
            capture_output=True,
            text=True,
            timeout=PULL_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OSError(str(exc)[:300]) from exc
    if result.returncode != 0:
        raise OSError((result.stderr.strip() or "docker pull failed")[:300])
