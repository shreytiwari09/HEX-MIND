"""Bring the database up to the newest schema (Alembic), at every backend start (PRD D90).

`upgrade_to_head` is safe to call on every start: a database already at the newest revision is
left alone, and a missing one is created. The migration scripts are found next to this package,
not relative to the working directory, so it works wherever the backend is started from.
"""

import asyncio
from pathlib import Path

from alembic.config import Config

from alembic import command
from app.db.session import sqlite_path

ALEMBIC_DIR = Path(__file__).resolve().parents[2] / "alembic"


def upgrade_to_head(database_url: str) -> None:
    path = sqlite_path(database_url)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    config = Config()
    config.set_main_option("script_location", str(ALEMBIC_DIR))
    config.attributes["database_url"] = database_url
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")


async def upgrade_to_head_async(database_url: str) -> None:
    """For callers that are already running in an event loop: Alembic works in a thread."""
    await asyncio.to_thread(upgrade_to_head, database_url)
