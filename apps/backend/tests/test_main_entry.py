import pytest

from app import __main__ as entry


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    seen: list[dict] = []
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **kw: seen.append({"args": a, **kw}))
    monkeypatch.setenv("HEXMIND_API_TOKEN", "test-token-0123456789abcdef")
    monkeypatch.setenv("HEXMIND_PORT", "54321")
    entry.get_settings.cache_clear()
    yield seen
    entry.get_settings.cache_clear()


def test_the_backend_does_not_reload_by_default(calls: list[dict]) -> None:
    entry.main([])

    assert calls[0]["reload"] is False
    assert calls[0]["port"] == 54321 and calls[0]["host"] == "127.0.0.1"


def test_reload_only_with_the_flag(calls: list[dict]) -> None:
    entry.main(["--reload"])

    assert calls[0]["reload"] is True
