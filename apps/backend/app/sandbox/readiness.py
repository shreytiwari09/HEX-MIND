"""What the sandbox needs on this computer: Docker running, the allow-listed base images, and
Git (PRD D92). The Welcome screen shows it and offers to download missing images.

Blocking (subprocess), like the rest of the sandbox: call from a thread. The image list is
`Settings.sandbox_images`; `scripts/setup.mjs` keeps its own copy of the default list."""

import shutil
import subprocess

from app.sandbox.runner import docker_available

PULL_TIMEOUT_S = 900


def docker_status() -> tuple[bool, str | None]:
    """Is the Docker daemon answering? The second value says why not."""
    return docker_available()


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
