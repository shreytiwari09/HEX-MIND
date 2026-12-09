import logging
import os
from pathlib import Path

import pytest

from app.config import Settings


def test_langsmith_tracing_is_off() -> None:
    """LangChain must never send traces to LangSmith: nothing leaves the machine."""
    import app.config  # noqa: F401  (importing the settings module sets the defaults)

    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"


TOKEN = "test-token-0123456789abcdef"


def sqlite_url(folder: Path) -> str:
    return f"sqlite+aiosqlite:///{(folder / 'hexmind.db').as_posix()}"


def test_the_database_is_a_sqlite_file_in_the_data_dir_by_default(tmp_path: Path) -> None:
    settings = Settings(api_token=TOKEN, data_dir=tmp_path, _env_file=None)

    assert settings.database_url == sqlite_url(tmp_path)


def test_a_postgres_url_from_an_old_env_is_ignored_with_one_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="app.config"):
        settings = Settings(
            api_token=TOKEN,
            data_dir=tmp_path,
            database_url="postgresql+asyncpg://hexmind:secret@127.0.0.1:5433/hexmind",
            _env_file=None,
        )

    assert settings.database_url == sqlite_url(tmp_path)
    warnings = [r for r in caplog.records if "PostgreSQL is no longer used" in r.getMessage()]
    assert len(warnings) == 1 and str(tmp_path) in warnings[0].getMessage()
    assert "secret" not in caplog.text  # the old URL's password is never logged


def test_leftover_database_keys_in_an_old_env_file_do_not_break_the_settings(
    tmp_path: Path,
) -> None:
    env = tmp_path / ".env"
    env.write_text(
        f"HEXMIND_API_TOKEN={TOKEN}\n"
        "HEXMIND_DB_PASSWORD=hunter2\n"
        "HEXMIND_DATABASE_URL=postgresql+asyncpg://hexmind:hunter2@127.0.0.1:5433/hexmind\n"
        f"HEXMIND_DATA_DIR={tmp_path.as_posix()}\n"
    )

    settings = Settings(_env_file=env)  # type: ignore[call-arg]

    assert settings.database_url == sqlite_url(tmp_path)


def test_an_explicit_sqlite_url_is_kept(tmp_path: Path) -> None:
    url = f"sqlite+aiosqlite:///{(tmp_path / 'other.db').as_posix()}"

    assert Settings(api_token=TOKEN, database_url=url, _env_file=None).database_url == url
