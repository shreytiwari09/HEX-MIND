"""Wakes event streams when a run gets new events (PRD §12.4, decision D4: push, not polling).

Everything runs in one process now, so this is a plain in-process notifier. `append_event` notes
the run in its session, and the session's commit (db/session.py) calls `notify` once the event is
really stored. Each stream subscribed to that run has an `asyncio.Event` that is set. Streams read
the events themselves, ordered by `seq`; the wake-up only says "look again". A slow safety poll in
the stream covers anything missed, so a stream never stalls.
"""

import asyncio
import contextlib
import uuid
from collections.abc import Iterator


class EventHub:
    def __init__(self) -> None:
        self._waiters: dict[uuid.UUID, set[asyncio.Event]] = {}

    async def ensure_started(self) -> None:
        """Nothing to start; kept so callers need not know the hub holds no connection."""

    def notify(self, run_id: uuid.UUID) -> None:
        for waiter in self._waiters.get(run_id, ()):
            waiter.set()

    @contextlib.contextmanager
    def subscribe(self, run_id: uuid.UUID) -> Iterator[asyncio.Event]:
        """An event that is set whenever `run_id` has new events. Clear it, then read, then
        wait on it: a notification that arrives in between is never lost."""
        waiter = asyncio.Event()
        self._waiters.setdefault(run_id, set()).add(waiter)
        try:
            yield waiter
        finally:
            waiters = self._waiters.get(run_id)
            if waiters is not None:
                waiters.discard(waiter)
                if not waiters:
                    del self._waiters[run_id]

    async def stop(self) -> None:
        """Wake every stream so none waits on a hub that is going away."""
        for waiters in list(self._waiters.values()):
            for waiter in waiters:
                waiter.set()
