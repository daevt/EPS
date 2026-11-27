"""Result-wait sweeper (T075; spec FR-026, AS-6, analysis H2).

A PENDING attempt with no provider result after ``PROVIDER_RESULT_WAIT_SECONDS`` becomes
UNKNOWN (query-only). It never touches final attempts or escrow state, and takes the
escrow lock first so it cannot race a confirmation.
"""

import asyncio
import contextlib
import logging
from datetime import timedelta

from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import clock
from app.core.locking import lock_escrow_row
from app.db import get_sessionmaker, transaction
from app.modules.audit import service as audit
from app.modules.payments import repository

log = logging.getLogger("eps.sweeper")


def run_once(session: Session) -> int:
    """Mark stale PENDING attempts UNKNOWN. Returns how many were changed."""
    settings = get_settings()
    cutoff = clock.now() - timedelta(seconds=settings.PROVIDER_RESULT_WAIT_SECONDS)
    candidates = repository.stale_pending(session, cutoff)
    session.commit()
    changed = 0
    for attempt_id, escrow_id in candidates:
        with transaction(session):
            lock_escrow_row(session, escrow_id)
            attempt = repository.get_for_update(session, attempt_id)
            if attempt is None or attempt.status != "PENDING":
                continue
            attempt.status = "UNKNOWN"
            session.flush()
            audit.record(session, actor_type="SYSTEM", event_type="ATTEMPT_UNKNOWN",
                         escrow_id=escrow_id, entity_type="payment_attempt",
                         entity_id=attempt.id, previous_state="PENDING", new_state="UNKNOWN",
                         reason="no provider result within the result-wait period",
                         details={"reference": attempt.reference})
            changed += 1
    return changed


def _run_with_new_session() -> int:
    session = get_sessionmaker()()
    try:
        return run_once(session)
    finally:
        session.close()


async def loop() -> None:  # pragma: no cover - exercised in deployment
    interval = get_settings().RESULT_SWEEPER_INTERVAL_SECONDS
    while True:
        try:
            await run_in_threadpool(_run_with_new_session)
        except Exception:  # keep sweeping even if one run fails
            log.exception("result sweeper run failed")
        await asyncio.sleep(interval)


@contextlib.asynccontextmanager
async def lifespan_task(enabled: bool):  # pragma: no cover - wiring only
    task = asyncio.create_task(loop()) if enabled else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
