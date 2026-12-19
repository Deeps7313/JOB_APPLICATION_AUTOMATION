"""Background worker entry point. Phase 1: process lifecycle only.

Phase 1 ships the process and its lifecycle, not the jobs. No scheduled task is
registered yet, so the worker only proves that it starts, loads validated
configuration and emits a heartbeat. Scheduled discovery and application
preparation arrive in Phase 12.

Three deliberate constraints:

- The worker reads the same validated settings as the API, so a misconfigured
  secret fails here too instead of surfacing at the first background run.
- It imports neither the browser automation package nor the submission guard.
  Submission is never a worker responsibility, and structuring the imports this
  way means a defect in a scheduled task cannot reach an irreversible action.
- Shutdown is cooperative: SIGTERM sets an event the loop is waiting on rather
  than killing the process mid-write.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)

#: How often the idle worker logs that it is alive.
HEARTBEAT_INTERVAL_SECONDS = 60


async def run(settings: Settings, *, once: bool = False) -> None:
    """Heartbeat loop until signalled to stop.

    ``once`` exists so tests and a smoke check can exercise the loop without
    waiting a minute or needing to send a signal.
    """
    configure_logging(settings)
    stop = asyncio.Event()

    _install_stop_handlers(stop)

    logger.info(
        "worker_startup",
        extra={"app_env": settings.app_env, "jobs_registered": 0},
    )
    try:
        while not stop.is_set():
            logger.info("worker_heartbeat", extra={"jobs_registered": 0})
            if once:
                return
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=HEARTBEAT_INTERVAL_SECONDS)
    finally:
        logger.info("worker_shutdown", extra={"jobs_registered": 0})


def _install_stop_handlers(stop: asyncio.Event) -> None:
    """Request cooperative shutdown on SIGTERM and SIGINT.

    ``add_signal_handler`` is not available on every platform (notably Windows),
    and a missing handler must not stop the worker from starting, so the failure
    is ignored deliberately: the default signal behaviour still terminates.
    """
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
            loop.add_signal_handler(sig, stop.set)


def main() -> None:
    """Console entry point used by the container command."""
    asyncio.run(run(get_settings()))


if __name__ == "__main__":
    main()
