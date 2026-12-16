"""Purge of the measurements (ADR 0033): rows older than the retention are
deleted from the three tables of the measures file, once an hour, whatever
reads the media servers (the Core itself or their agents)."""

import asyncio
import contextlib
import logging
import time

from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from osmiracore.models import InstanceSample, NodeMetric, SrtSample

log = logging.getLogger(__name__)

PURGE_EVERY_S = 3600.0
TABLES = (SrtSample, InstanceSample, NodeMetric)


def purge(session_factory: sessionmaker[Session], retention_days: float, now: float) -> int:
    """Delete the measurements older than the retention; returns the rows removed."""
    limit = now - retention_days * 86400
    removed = 0
    with session_factory() as session:
        for table in TABLES:
            removed += session.execute(delete(table).where(table.ts < limit)).rowcount or 0
        session.commit()
    return removed


async def run_purge(
    session_factory: sessionmaker[Session],
    retention_days: float,
    stop: asyncio.Event,
    every_s: float = PURGE_EVERY_S,
) -> None:
    """Purge at start, then every `every_s`, until `stop` is set."""
    while not stop.is_set():
        try:
            removed = await asyncio.to_thread(purge, session_factory, retention_days, time.time())
            if removed:
                log.info(
                    "measurements: %d rows older than %g days deleted", removed, retention_days
                )
        except Exception:  # never let one failure stop the purge
            log.exception("measurements purge failed")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), every_s)
