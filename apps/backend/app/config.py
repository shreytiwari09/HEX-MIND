import logging
import os
import sys

# LangChain (used by LangGraph) can send traces to LangSmith. Nothing leaves this machine, so
# tracing is off unless someone sets these on purpose. Set before any LangChain import.
os.environ.setdefault("LANGSMITH_TRACING", "false")
os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")

from collections.abc import Mapping  # noqa: E402
from functools import lru_cache  # noqa: E402
from ipaddress import ip_address  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Literal  # noqa: E402

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator  # noqa: E402
from pydantic_settings import BaseSettings, SettingsConfigDict  # noqa: E402

# apps/backend/app/config.py -> repository root
ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


def default_data_dir(platform: str = sys.platform, environ: Mapping[str, str] = os.environ) -> Path:
    """Where the app keeps its files when HEXMIND_DATA_DIR is not set (the desktop app sets it
    to its own user-data folder): Application Support on macOS, %LOCALAPPDATA% on Windows,
    ~/.local/share elsewhere."""
    if platform == "win32" and "LOCALAPPDATA" in environ:
        return Path(environ["LOCALAPPDATA"]) / "hexmind"
    if platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "hexmind"
    return Path.home() / ".local" / "share" / "hexmind"


DEFAULT_DATA_DIR = default_data_dir()


INSTALLED_APP_ORIGIN = "app://hexmind"
DATABASE_FILE_NAME = "hexmind.db"

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HEXMIND_", env_file=ROOT_ENV_FILE, extra="ignore")

    api_token: str = Field(min_length=16)
    host: str = "127.0.0.1"
    port: int = 8765
    cors_origins: list[str] = ["http://localhost:5173"]

    @field_validator("cors_origins")
    @classmethod
    def _installed_app_origin(cls, value: list[str]) -> list[str]:
        """The installed desktop app serves its screens from app://hexmind (PRD D80); it is
        always allowed, so an older .env listing only the dev server keeps working."""
        return value if INSTALLED_APP_ORIGIN in value else [*value, INSTALLED_APP_ORIGIN]

    # SQLite (PRD D90). Empty means `hexmind.db` in the data dir; see `_sqlite_database`.
    database_url: str = ""

    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    # Ollama's default context window is small; prompts carry project context.
    ollama_num_ctx: int = 8192
    # Local generation of a long answer can take minutes on modest hardware.
    ollama_timeout_s: float = 600

    # Hosted providers (OpenAI-compatible APIs). A provider without a key is not used.
    groq_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("HEXMIND_GROQ_API_KEY", "GROQ_API_KEY")
    )
    groq_model: str = "openai/gpt-oss-120b"
    gemini_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("HEXMIND_GEMINI_API_KEY", "GEMINI_API_KEY")
    )
    gemini_model: str = "gemini-3.5-flash"
    # Web search for Advanced research (D62). The key can also be saved in the OS key store,
    # which is tried first.
    tavily_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("HEXMIND_TAVILY_API_KEY", "TAVILY_API_KEY", "TAVILY_KEY"),
    )

    # Researchers that look things up at the same time (PRD D96). They only read, so they cannot
    # conflict; 1 means one after another, for providers with small per-minute limits.
    research_concurrency: int = 3

    # Provider selection policy: tried in this order, skipping unconfigured or unavailable
    # providers. Optional per-complexity orders ({"low": ["ollama", ...]}) override it.
    provider_order: list[str] = ["groq", "gemini", "ollama"]
    provider_order_by_complexity: dict[str, list[str]] = {}
    # A call's purpose can have its own order. Research reads whole web pages, which are too big
    # for Groq's free per-minute token limit (measured live on 2026-11-21: Groq rejected or
    # rate-limited 4 calls and took 228 s for 19 calls, where Gemini took 37 s for 4), so
    # Gemini goes first; Groq stays a fallback. Providers without a key are skipped.
    provider_order_by_purpose: dict[str, list[str]] = {"research": ["gemini", "groq", "ollama"]}
    # How long a provider is skipped after quota exhaustion (unless it sends Retry-After).
    quota_cooldown_s: float = 300
    # Refresh the models.dev catalog in the background at startup (a plain public GET; no user
    # data is sent). Off, the cached copy is used and the Refresh button still works.
    catalog_auto_refresh: bool = True
    # Where API keys are kept: the OS keychain, or (tests, throwaway sessions) this process only.
    key_store: Literal["keyring", "memory"] = "keyring"
    # Apply also writes the team's working notes (`.hex/mission/`: plan, handoffs, validator
    # reports) into the user's project. Off: they stay with the mission (D83). The run contract
    # (`.hex/project.json`) is always applied.
    apply_mission_files: bool = False

    # Approximate token budget for the context bundle sent with chat/router prompts.
    context_budget_tokens: int = 5000
    # Below this Router confidence, Auto mode asks for clarification instead of editing.
    router_min_confidence: float = 0.6

    # Files larger than this are not opened in the editor.
    max_editor_file_bytes: int = 2 * 1024 * 1024

    # App-owned state outside any workspace: run worktrees, user skills.
    data_dir: Path = DEFAULT_DATA_DIR

    # Worker swarm.
    worker_concurrency: int = 2
    # Workers renew their task lease every quarter lease while they work on it.
    task_lease_s: int = 600
    agent_max_iterations: int = 15
    review_max_rounds: int = 2
    # When every provider fails for the Reviewer, retry the review after these pauses (seconds)
    # before giving up: an outage is not a verdict.
    review_retry_delays_s: list[float] = [20.0, 60.0]

    # Sandbox for checks. Only these images may be used, whatever a project profile says.
    sandbox_images: list[str] = ["node:22-alpine", "python:3.11-slim"]
    # Start a completed mission's app (when it has a start command and port) and post the link
    # in the mission's chat (D71).
    app_autorun_after_mission: bool = True
    sandbox_timeout_s: int = 120

    # Response cache for replays (PRD §15.2): off, readwrite (use and fill), replay_only (never
    # live).
    response_cache: Literal["off", "readwrite", "replay_only"] = "off"

    # OpenTelemetry: OTLP/HTTP traces endpoint, e.g. http://127.0.0.1:4318/v1/traces.
    otlp_endpoint: str | None = None
    # Keep finished spans in the database so traces render offline (sanitised: no prompts or
    # secrets).
    store_traces: bool = True

    @model_validator(mode="after")
    def _sqlite_database(self) -> "Settings":
        """The database is one SQLite file in the data dir. An older `.env` may still point at
        PostgreSQL (the setup of earlier versions wrote that URL): it is ignored, with a warning,
        and the old data is not migrated."""
        url = self.database_url.strip()
        default = f"sqlite+aiosqlite:///{(self.data_dir / DATABASE_FILE_NAME).as_posix()}"
        if url.startswith("postgres"):
            logger.warning("PostgreSQL is no longer used; using SQLite at %s", default)
            url = ""
        self.database_url = url or default
        return self

    @field_validator("host")
    @classmethod
    def host_must_be_loopback(cls, value: str) -> str:
        if value != "localhost" and not ip_address(value).is_loopback:
            raise ValueError("backend must bind to a loopback address")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # api_token comes from the environment
