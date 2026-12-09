"""When this backend process started, for `/api/health` and mission reports (PRD D94). Imported
first by `app.main`, so the time is that of the process, not of the first request."""

import time
from datetime import UTC, datetime

STARTED_AT = datetime.now(UTC)
_STARTED = time.monotonic()


def uptime_s() -> float:
    """Seconds since the process started (monotonic: a changed system clock does not move it)."""
    return round(time.monotonic() - _STARTED, 1)
