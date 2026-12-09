"""The SQLite database (PRD D90): the settings every connection gets, exact money, aware times,
migrations that can run twice, and event streams woken only by a commit."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from app.db.migrate import upgrade_to_head
from app.db.models import LLMCall, Project, Run
from app.db.money import total
from app.events.log import EventType, append_event
from app.metrics.service import percentile


async def make_run(app: FastAPI, tmp_path: Path) -> uuid.UUID:
    async with app.state.sessionmaker.begin() as session:
        project = Project(name="p", workspace_path=str(tmp_path))
        session.add(project)
        await session.flush()
        run = Run(project_id=project.id, title="r")
        session.add(run)
        await session.flush()
        return run.id


async def test_every_connection_runs_in_wal_mode_with_a_busy_timeout_and_foreign_keys(
    app: FastAPI,
) -> None:
    async with app.state.engine.connect() as conn:
        values = {
            pragma: (await conn.execute(text(f"PRAGMA {pragma}"))).scalar_one()
            for pragma in ("journal_mode", "busy_timeout", "foreign_keys", "synchronous")
        }

    assert values == {
        "journal_mode": "wal",
        "busy_timeout": 30_000,
        "foreign_keys": 1,
        "synchronous": 1,  # NORMAL
    }


async def test_a_cost_is_stored_to_the_last_digit_and_added_exactly(
    app: FastAPI, tmp_path: Path
) -> None:
    run_id = await make_run(app, tmp_path)
    async with app.state.sessionmaker.begin() as session:
        for cost in ("0.1", "0.2", "0.000001"):
            session.add(
                LLMCall(
                    run_id=run_id, purpose="coder", provider="p", model="m", latency_ms=1,
                    est_cost_usd=Decimal(cost),
                )
            )  # fmt: skip
    async with app.state.sessionmaker() as session:
        stored = list(await session.scalars(select(LLMCall.est_cost_usd)))

    assert all(isinstance(c, Decimal) for c in stored)
    assert total(stored) == Decimal("0.300001")  # floats would give 0.30000100000000003


async def test_times_come_back_as_aware_utc_and_a_naive_one_is_refused(
    app: FastAPI, tmp_path: Path
) -> None:
    run_id = await make_run(app, tmp_path)
    moment = datetime(2026, 12, 9, 12, 0, 0, 123456, tzinfo=timezone(timedelta(hours=5)))
    async with app.state.sessionmaker.begin() as session:
        (await session.get(Run, run_id)).started_at = moment  # type: ignore[union-attr]
    async with app.state.sessionmaker() as session:
        run = await session.get(Run, run_id)

    assert run is not None and run.started_at == moment
    assert run.started_at.utcoffset() == timedelta(0) and run.started_at.tzinfo is UTC
    assert run.created_at.tzinfo is UTC
    with pytest.raises(Exception, match="naive datetime"):
        async with app.state.sessionmaker.begin() as session:
            (await session.get(Run, run_id)).finished_at = datetime(2026, 1, 1)  # type: ignore[union-attr]


def test_migrating_twice_is_harmless_and_creates_the_folder(tmp_path: Path) -> None:
    url = f"sqlite+aiosqlite:///{(tmp_path / 'new' / 'hexmind.db').as_posix()}"

    upgrade_to_head(url)
    upgrade_to_head(url)

    database = make_url(url).database
    assert database is not None and Path(database).is_file()


async def test_a_stream_is_woken_by_a_commit_and_not_by_a_rollback(
    app: FastAPI, tmp_path: Path
) -> None:
    run_id = await make_run(app, tmp_path)
    hub = app.state.event_hub
    payload = {"title": "t", "parent_run_id": None, "triggering_message_id": None}

    with hub.subscribe(run_id) as wake:
        session = app.state.sessionmaker()
        async with session:
            await append_event(session, run_id, EventType.RUN_CREATED, payload=payload)
            assert not wake.is_set()  # not before the commit: nothing could be read yet
            await session.rollback()
        assert not wake.is_set()

        async with app.state.sessionmaker.begin() as session:
            await append_event(session, run_id, EventType.RUN_CREATED, payload=payload)
        await asyncio.wait_for(wake.wait(), 1)


def test_percentiles_interpolate_between_the_closest_ranks() -> None:
    values = [100, 200, 300, 400]

    assert percentile(values, 0.5) == 250
    assert percentile(values, 0.95) == pytest.approx(385)
    assert percentile([7], 0.95) == 7
    assert percentile([], 0.5) is None
