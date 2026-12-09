"""`python -m app --check`: a self-test of an installed (bundled) backend (PRD D93).

It imports everything the backend loads at start, builds the FastAPI app, reads the data files
that ship inside the package and migrates a throwaway SQLite database, so a bundle with a
missing library, data file or migration fails at build time instead of on a user's machine. It
needs no `.env`, no network and no key store, and it never touches the real data folder.
"""

import importlib
import tempfile
from pathlib import Path

REQUIRED_TABLES = {"projects", "runs", "agent_events", "missions"}
SHIPPED_FILES = (
    "providers/pricing.yaml",
    "catalog/model_profiles.yaml",
    "catalog/role_requirements.yaml",
    "workspace/worktree_excludes.txt",
    "sandbox/egress_proxy.py",
)


def run_check() -> list[str]:
    """Run every step and return what passed, in order; the first failure raises."""
    passed: list[str] = []
    package_dir = Path(__file__).resolve().parent

    for module in ("app.main", "app.mcp_server.__main__", "app.mcp_server.tools"):
        importlib.import_module(module)
    passed.append("imports")

    missing = [name for name in SHIPPED_FILES if not (package_dir / name).is_file()]
    if missing:
        raise RuntimeError(f"files missing from the bundle: {', '.join(missing)}")
    from app.agents.persona import all_personas
    from app.providers.pricing import Pricing
    from app.skills.registry import SkillRegistry

    Pricing.load()
    if not all_personas():
        raise RuntimeError("no personas found")
    if not SkillRegistry().all():
        raise RuntimeError("no built-in skills found")
    passed.append("data files")

    from sqlalchemy import create_engine, inspect

    from app.config import Settings
    from app.db.migrate import ALEMBIC_DIR, upgrade_to_head
    from app.main import create_app

    if not ALEMBIC_DIR.is_dir():
        raise RuntimeError(f"migration scripts not found at {ALEMBIC_DIR}")
    with tempfile.TemporaryDirectory(prefix="hexmind-check-") as folder:
        data_dir = Path(folder)
        url = f"sqlite+aiosqlite:///{(data_dir / 'hexmind.db').as_posix()}"
        settings = Settings(
            _env_file=None,
            api_token="check-token-0123456789abcdef",
            data_dir=data_dir,
            database_url=url,
            key_store="memory",
            catalog_auto_refresh=False,
        )
        create_app(settings)
        passed.append("app")
        upgrade_to_head(url)
        engine = create_engine(f"sqlite:///{(data_dir / 'hexmind.db').as_posix()}")
        try:
            tables = set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
        absent = REQUIRED_TABLES - tables
        if absent:
            raise RuntimeError(f"migration did not create: {', '.join(sorted(absent))}")
    passed.append("migrations")
    return passed
