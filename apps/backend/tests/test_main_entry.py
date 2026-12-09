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


def test_check_runs_the_self_test_and_exits_zero(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[object] = []
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **kw: started.append(a))

    with pytest.raises(SystemExit) as stopped:
        entry.main(["--check"])

    assert stopped.value.code == 0
    assert capsys.readouterr().out.strip() == "ok"
    assert started == []  # the check never starts the server


def test_check_reports_a_failure_and_exits_non_zero(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> list[str]:
        raise RuntimeError("files missing from the bundle: providers/pricing.yaml")

    monkeypatch.setattr("app.check.run_check", broken)

    with pytest.raises(SystemExit) as stopped:
        entry.main(["--check"])

    assert stopped.value.code == 1
    assert "pricing.yaml" in capsys.readouterr().err
