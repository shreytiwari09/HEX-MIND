import asyncio

import httpx
import pytest
from fastapi import FastAPI

from app.sandbox import readiness

IMAGES = ["node:22-alpine", "python:3.11-slim"]


@pytest.fixture
def fake_docker(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Docker, Git and the image store faked: no real docker call is made."""
    state: dict = {"docker": (True, None), "git": True, "present": {"node:22-alpine"}, "pulled": []}
    monkeypatch.setattr(readiness, "docker_status", lambda: state["docker"])
    monkeypatch.setattr(readiness, "git_installed", lambda: state["git"])
    monkeypatch.setattr(readiness, "image_present", lambda image: image in state["present"])

    def pull(image: str) -> None:
        if state.get("pull_error"):
            raise OSError(state["pull_error"])
        state["pulled"].append(image)
        state["present"].add(image)

    monkeypatch.setattr(readiness, "pull_image", pull)
    return state


async def test_readiness_reports_docker_images_and_git(
    client: httpx.AsyncClient, fake_docker: dict
) -> None:
    body = (await client.get("/api/system/readiness")).json()

    assert body["docker"] is True and body["git"] is True
    assert body["images"] == {"node:22-alpine": True, "python:3.11-slim": False}
    assert body["pull"] == {"state": "idle", "image": None, "message": None}


async def test_readiness_when_docker_is_not_running(
    client: httpx.AsyncClient, fake_docker: dict
) -> None:
    fake_docker["docker"] = (False, "docker daemon not reachable")
    fake_docker["git"] = False

    body = (await client.get("/api/system/readiness")).json()

    assert body["docker"] is False and body["docker_error"] == "docker daemon not reachable"
    assert body["git"] is False
    assert body["images"] == {image: False for image in IMAGES}  # not asked without Docker


async def test_requires_the_token(client: httpx.AsyncClient) -> None:
    client.headers.pop("Authorization")
    assert (await client.get("/api/system/readiness")).status_code == 401
    assert (await client.post("/api/sandbox/images")).status_code == 401


async def test_download_pulls_only_the_missing_images(
    client: httpx.AsyncClient, app: FastAPI, fake_docker: dict
) -> None:
    response = await client.post("/api/sandbox/images")
    assert response.status_code == 202
    assert response.json()["state"] == "pulling"
    await app.state.services.background.wait_all()

    assert fake_docker["pulled"] == ["python:3.11-slim"]
    body = (await client.get("/api/system/readiness")).json()
    assert body["pull"]["state"] == "done"
    assert body["images"] == {image: True for image in IMAGES}


async def test_download_failure_is_reported(
    client: httpx.AsyncClient, app: FastAPI, fake_docker: dict
) -> None:
    fake_docker["pull_error"] = "network unreachable"

    await client.post("/api/sandbox/images")
    await app.state.services.background.wait_all()

    pull = (await client.get("/api/system/readiness")).json()["pull"]
    assert pull["state"] == "failed" and pull["message"] == "network unreachable"
    assert pull["image"] == "python:3.11-slim"


async def test_download_without_docker_fails_with_the_reason(
    client: httpx.AsyncClient, app: FastAPI, fake_docker: dict
) -> None:
    fake_docker["docker"] = (False, "docker daemon not reachable")

    await client.post("/api/sandbox/images")
    await app.state.services.background.wait_all()

    pull = (await client.get("/api/system/readiness")).json()["pull"]
    assert pull["state"] == "failed" and pull["message"] == "docker daemon not reachable"
    assert fake_docker["pulled"] == []


async def test_a_second_download_while_one_runs_starts_nothing_new(
    client: httpx.AsyncClient, app: FastAPI, fake_docker: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = asyncio.Event()
    loop = asyncio.get_running_loop()

    def slow_pull(image: str) -> None:
        asyncio.run_coroutine_threadsafe(release.wait(), loop).result(timeout=5)
        fake_docker["pulled"].append(image)

    monkeypatch.setattr(readiness, "pull_image", slow_pull)

    first = await client.post("/api/sandbox/images")
    second = await client.post("/api/sandbox/images")
    assert first.json()["state"] == "pulling" and second.json()["state"] == "pulling"
    release.set()
    await app.state.services.background.wait_all()

    assert fake_docker["pulled"] == ["python:3.11-slim"]
