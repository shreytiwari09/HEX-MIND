"""Is this computer ready to run the sandbox? Docker, the sandbox images, Git (PRD D92)."""

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from app.api.deps import ServicesDep, SettingsDep
from app.sandbox import readiness

logger = logging.getLogger(__name__)
router = APIRouter(tags=["system"])


class PullState(BaseModel):
    state: Literal["idle", "pulling", "done", "failed"] = "idle"
    image: str | None = None  # the image being downloaded, or the one that failed
    message: str | None = None


class Readiness(BaseModel):
    docker: bool
    docker_installed: bool = False  # true whenever Docker is running, too
    docker_error: str | None = None
    git: bool
    images: dict[str, bool]  # image name -> present on this computer
    pull: PullState


def _pull(request: Request) -> PullState:
    if not hasattr(request.app.state, "image_pull"):
        request.app.state.image_pull = PullState()
    return request.app.state.image_pull


@router.get("/system/readiness", response_model=Readiness)
async def get_readiness(request: Request, settings: SettingsDep) -> Readiness:
    (docker, docker_error), git = await asyncio.gather(
        asyncio.to_thread(readiness.docker_status), asyncio.to_thread(readiness.git_installed)
    )
    installed = docker or await asyncio.to_thread(readiness.docker_installed)
    images = {
        image: docker and await asyncio.to_thread(readiness.image_present, image)
        for image in settings.sandbox_images
    }
    return Readiness(
        docker=docker,
        docker_installed=installed,
        docker_error=docker_error,
        git=git,
        images=images,
        pull=_pull(request),
    )


@router.post("/system/docker/start", status_code=status.HTTP_202_ACCEPTED)
async def start_docker() -> dict[str, bool]:
    """Open Docker Desktop (fixed command, no input). Returns at once; the Welcome screen
    polls the readiness endpoint until the daemon answers."""
    try:
        await asyncio.to_thread(readiness.start_docker_desktop)
    except readiness.DockerStartError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return {"started": True}


async def _pull_missing(request: Request, images: list[str]) -> None:
    state = _pull(request)
    try:
        docker, error = await asyncio.to_thread(readiness.docker_status)
        if not docker:
            state.state, state.image = "failed", None
            state.message = error or "Docker is not running"
            return
        for image in images:
            state.image, state.message = image, None
            if await asyncio.to_thread(readiness.image_present, image):
                continue
            await asyncio.to_thread(readiness.pull_image, image)
        state.image, state.state = None, "done"
    except OSError as exc:
        state.state, state.message = "failed", str(exc)
    except Exception as exc:  # never leave the state on "pulling"
        logger.exception("image download failed")
        state.state, state.message = "failed", f"{type(exc).__name__}: {exc}"[:300]


@router.post("/sandbox/images", response_model=PullState, status_code=status.HTTP_202_ACCEPTED)
async def download_images(
    request: Request, services: ServicesDep, settings: SettingsDep
) -> PullState:
    """Download the sandbox images that are missing, in the background. Poll the readiness
    endpoint for progress. A second call while one is running changes nothing."""
    state = _pull(request)
    if state.state == "pulling":
        return state
    state.state, state.image, state.message = "pulling", None, None
    services.background.spawn(
        _pull_missing(request, list(settings.sandbox_images)), name="image-pull"
    )
    return state
