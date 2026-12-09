"""Exact money sums. Costs are stored as text (`Money` in models.py), so SQL would add them as
floats; they are added here, as Decimals, from the rows themselves."""

import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import LLMCall


def total(values: Iterable[Decimal | None]) -> Decimal:
    """The sum of the known amounts (a missing price counts as nothing, as SQL's SUM does)."""
    return sum((v for v in values if v is not None), Decimal(0))


async def spent_on(session: AsyncSession, *where: Any) -> Decimal:
    """What the model calls matching `where` cost, to the last digit."""
    return total(await session.scalars(select(LLMCall.est_cost_usd).where(*where)))


async def spent_by_run(session: AsyncSession, run_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    rows = await session.execute(
        select(LLMCall.run_id, LLMCall.est_cost_usd).where(LLMCall.run_id.in_(run_ids))
    )
    out: dict[uuid.UUID, Decimal] = {}
    for run_id, cost in rows:
        out[run_id] = out.get(run_id, Decimal(0)) + (cost or Decimal(0))
    return out
