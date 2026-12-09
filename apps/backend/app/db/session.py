"""The SQLite engine and sessions (PRD D90).

One file (`hexmind.db` in the data dir) in WAL mode, so readers never block the writer. Every
transaction starts with `BEGIN IMMEDIATE`: it takes the database's single write lock at once,
so two transactions never race to upgrade a read into a write, and a waiting transaction just
queues (up to `busy_timeout`) instead of failing. This is what keeps `runs.last_event_seq` and
the event hash chain gap-free, as `SELECT ... FOR UPDATE` did on PostgreSQL.

The rule that follows: a transaction must be short. Never hold one open across a model call, a
sandbox run, a subprocess or any other long await, and never open a second session while one is
open (it would wait for the first one's lock). Do the slow work first, then write.
"""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import Request
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session

BUSY_TIMEOUT_MS = 30_000
PRAGMAS = (
    "PRAGMA journal_mode=WAL",
    f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}",
    "PRAGMA foreign_keys=ON",
    "PRAGMA synchronous=NORMAL",
)
# `session.info` key under which `append_event` collects the runs that got events in the open
# transaction, and under which the sessionmaker carries the hub that is told after the commit.
EVENT_RUNS = "event_runs"
EVENT_HUB = "event_hub"


def sqlite_path(database_url: str) -> Path | None:
    """The database file of a SQLite URL, or None (in memory, or not SQLite)."""
    url = make_url(database_url)
    if not url.drivername.startswith("sqlite") or url.database in (None, "", ":memory:"):
        return None
    return Path(url.database)


def create_engine(database_url: str) -> AsyncEngine:
    path = sqlite_path(database_url)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_async_engine(database_url)

    @event.listens_for(engine.sync_engine, "connect")
    def _on_connect(dbapi_connection: Any, _record: Any) -> None:
        # Our own BEGIN (below) instead of the driver's implicit one.
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        try:
            for pragma in PRAGMAS:
                cursor.execute(pragma)
        finally:
            cursor.close()

    @event.listens_for(engine.sync_engine, "begin")
    def _on_begin(connection: Any) -> None:
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def create_sessionmaker(
    engine: AsyncEngine, event_hub: Any | None = None
) -> async_sessionmaker[AsyncSession]:
    """Sessions that do not expire objects at commit. With an `event_hub`, every commit that
    wrote events tells it which runs have new ones (the event stream wakes up)."""
    info = {EVENT_HUB: event_hub} if event_hub is not None else None
    return async_sessionmaker(engine, expire_on_commit=False, info=info)


@event.listens_for(Session, "after_commit")
def _notify_event_streams(session: Session) -> None:
    runs = session.info.pop(EVENT_RUNS, None)
    hub = session.info.get(EVENT_HUB)
    if runs and hub is not None:
        for run_id in runs:
            hub.notify(run_id)


@event.listens_for(Session, "after_rollback")
def _forget_event_runs(session: Session) -> None:
    session.info.pop(EVENT_RUNS, None)


async def release(session: AsyncSession) -> None:
    """End the session's current transaction, so its write lock is not held while the caller does
    something slow (a network call, git, a subprocess) or hands over to code that opens another
    session. Loaded objects stay usable; the next statement starts a new transaction."""
    await session.commit()


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Request-scoped session; commits when the handler succeeds, rolls back otherwise."""
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise
