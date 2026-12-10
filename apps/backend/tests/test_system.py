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
    monkeypatch.setattr(readiness, "docker_installed", lambda: state.get("installed", True))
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
    assert body["docker_installed"] is True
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
    assert (await client.post("/api/system/docker/start")).status_code == 401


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


async def test_readiness_tells_installed_from_not_installed(
    client: httpx.AsyncClient, fake_docker: dict
) -> None:
    fake_docker["docker"] = (False, "docker daemon not reachable")
    fake_docker["installed"] = True
    assert (await client.get("/api/system/readiness")).json()["docker_installed"] is True

    fake_docker["installed"] = False
    assert (await client.get("/api/system/readiness")).json()["docker_installed"] is False

    fake_docker["docker"] = (True, None)  # running means installed, whatever the check says
    assert (await client.get("/api/system/readiness")).json()["docker_installed"] is True


# --- docker_installed and starting Docker Desktop -------------------------------------------


@pytest.fixture
def platform(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """Fake OS, empty PATH lookup and nothing on disk; tests switch pieces on."""
    state = {"os": "darwin", "cli": None, "win_exe": tmp_path / "Docker Desktop.exe"}
    monkeypatch.setattr(readiness, "_platform", lambda: state["os"])
    monkeypatch.setattr(readiness.shutil, "which", lambda name: state["cli"])
    monkeypatch.setattr(readiness, "_mac_app_paths", lambda: [tmp_path / "Docker.app"])
    monkeypatch.setattr(readiness, "_windows_docker_exe", lambda: state["win_exe"])
    state["mac_app"] = tmp_path / "Docker.app"
    return state


def test_docker_installed_when_the_cli_is_on_path(platform: dict) -> None:
    platform["cli"] = "/usr/local/bin/docker"
    assert readiness.docker_installed() is True


def test_docker_installed_by_the_mac_app_bundle(platform: dict) -> None:
    assert readiness.docker_installed() is False
    platform["mac_app"].mkdir()
    assert readiness.docker_installed() is True


def test_docker_installed_by_the_windows_exe(platform: dict) -> None:
    platform["os"] = "win32"
    assert readiness.docker_installed() is False
    platform["win_exe"].write_text("")
    assert readiness.docker_installed() is True


def test_docker_not_installed_on_linux_without_the_cli(platform: dict) -> None:
    platform["os"] = "linux"
    assert readiness.docker_installed() is False


@pytest.fixture
def launched(monkeypatch: pytest.MonkeyPatch) -> dict:
    calls: dict = {"run": [], "popen": []}

    def run(args, **kwargs):
        calls["run"].append(args)

    class FakePopen:
        def __init__(self, args, **kwargs):
            calls["popen"].append((args, kwargs))

    monkeypatch.setattr(readiness.subprocess, "run", run)
    monkeypatch.setattr(readiness.subprocess, "Popen", FakePopen)
    return calls


async def test_start_docker_opens_the_mac_app(
    client: httpx.AsyncClient, platform: dict, launched: dict
) -> None:
    platform["mac_app"].mkdir()
    response = await client.post("/api/system/docker/start")

    assert response.status_code == 202 and response.json() == {"started": True}
    assert launched["run"] == [["open", "-a", "Docker"]] and launched["popen"] == []


async def test_start_docker_launches_the_windows_exe_detached(
    client: httpx.AsyncClient, platform: dict, launched: dict
) -> None:
    platform["os"] = "win32"
    platform["win_exe"].write_text("")
    response = await client.post("/api/system/docker/start")

    assert response.status_code == 202
    assert launched["run"] == []
    ((args, kwargs),) = launched["popen"]
    assert args == [str(platform["win_exe"])]
    expected = getattr(readiness.subprocess, "DETACHED_PROCESS", 0) | getattr(
        readiness.subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    assert kwargs["creationflags"] == expected


async def test_start_docker_when_not_installed_is_a_409(
    client: httpx.AsyncClient, platform: dict, launched: dict
) -> None:
    response = await client.post("/api/system/docker/start")

    assert response.status_code == 409
    assert response.json()["detail"] == "Docker Desktop is not installed"
    assert launched["run"] == [] and launched["popen"] == []


async def test_start_docker_on_linux_is_a_409(
    client: httpx.AsyncClient, platform: dict, launched: dict
) -> None:
    platform["os"] = "linux"
    platform["cli"] = "/usr/bin/docker"
    response = await client.post("/api/system/docker/start")

    assert response.status_code == 409
    assert response.json()["detail"] == "Start the Docker service yourself"
    assert launched["run"] == [] and launched["popen"] == []
