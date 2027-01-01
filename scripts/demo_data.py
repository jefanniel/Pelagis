"""Demo data for a demo deployment (PELAGIS_DEMO_DATA=1). Does nothing when it is off.

  python -m scripts.demo_data init      demo accounts, and the demo lots if none of them is open
  python -m scripts.demo_data reset     back to the seed state now (apps/main_api/services/demo_data.py)
  python -m scripts.demo_data schedule  the same lot check, then reset once a day at
                                        PELAGIS_DEMO_RESET_AT until stopped

`init` runs in docker/init.sh; `schedule` is the demo-reset service in
docker-compose.prod.yml.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from datetime import datetime, time, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

from apps.main_api.config import MainSettings
from apps.main_api.db.session import session_factory

logger = logging.getLogger("demo_data")

RETRY_SECONDS = 600


def _seed_accounts(settings) -> None:
    from apps.main_api.db.user_repository import SqlUserRepository
    from apps.main_api.services.session import seed_demo_users

    seed_demo_users(SqlUserRepository(session_factory(settings)))


def _open_demo_lots(settings) -> int:
    from sqlalchemy import func, select

    from apps.main_api.db.models import Lot
    from scripts.seed_demo_lots import DEMO_PREFIX

    # The end time as well as the status: a lot past its end stays "active"
    # until something reads the marketplace.
    with session_factory(settings)() as session:
        return session.scalar(select(func.count()).select_from(Lot).where(
            Lot.id.startswith(DEMO_PREFIX, autoescape=True), Lot.status == "active",
            Lot.auction_ends_at > datetime.now(timezone.utc))) or 0


def _seed_lots(settings) -> None:
    from scripts.seed_agent_demo import seed as seed_agent_lots
    from scripts.seed_demo_lots import seed_marketplace

    now = datetime.now(timezone.utc)
    with session_factory(settings)() as session:
        seed_marketplace(session, now, reset=False)
        session.flush()
        seed_agent_lots(session, now)  # commits


def ensure_open_lots(settings) -> str:
    """'kept' while any demo lot is open, else 'seeded'. Seeding replaces the
    demo lots and the bids on them, in one transaction; accounts, mandates and
    lots published by hand stay."""
    if _open_demo_lots(settings):
        return "kept"
    _seed_lots(settings)
    return "seeded"


def init(settings) -> str:
    """'off', 'seeded' or 'kept'."""
    if not settings.demo_data:
        return "off"
    _seed_accounts(settings)
    return ensure_open_lots(settings)


def reset(settings) -> dict:
    from apps.main_api.services.demo_data import reset_demo

    return reset_demo(session_factory(settings))


def next_reset(after: datetime, at: time, zone: str) -> datetime:
    """The first `at` o'clock in `zone` later than `after`, in UTC."""
    local = after.astimezone(ZoneInfo(zone))
    day = local.date() if local.time() < at else local.date() + timedelta(days=1)
    return datetime.combine(day, at, ZoneInfo(zone)).astimezone(timezone.utc)


def _until_done(name: str, job: Callable[[], object], wait: Callable[[float | None], bool]) -> bool:
    """Run `job` until it works, RETRY_SECONDS apart. False when stopped first."""
    attempt = 1
    while True:
        try:
            logger.info("%s: %s", name, job())
            return True
        # The seed scripts raise SystemExit for a missing species, which would
        # otherwise end the service.
        except (Exception, SystemExit):
            logger.exception("%s FAILED (attempt %d). Its changes were rolled back. Trying again in %d minutes.",
                             name, attempt, RETRY_SECONDS // 60)
        attempt += 1
        if wait(RETRY_SECONDS):
            return False


def schedule(settings, wait: Callable[[float | None], bool],
             now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
    """Reset once a day at `demo_reset_at`, until `wait` returns True. Starting
    does not reset; it only seeds the demo lots when none is open. Whatever fails
    (the database restarting, say) is tried again until it works. With demo data
    off it only waits: exiting would restart the service."""
    if not settings.demo_data:
        logger.info("PELAGIS_DEMO_DATA is off; nothing to reset")
        wait(None)
        return
    # Before the lot check: one that is retried past the reset time must not skip that reset.
    target = next_reset(now(), settings.demo_reset_at, settings.demo_reset_timezone)
    if not _until_done("demo lots at start", lambda: ensure_open_lots(settings), wait):
        return
    while True:
        logger.info("next demo reset: %s", target.astimezone(ZoneInfo(settings.demo_reset_timezone)).isoformat())
        while (left := (target - now()).total_seconds()) > 0:
            if wait(left):
                return
        if not _until_done("demo reset", lambda: reset(settings), wait):
            return
        target = next_reset(max(now(), target), settings.demo_reset_at, settings.demo_reset_timezone)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("init", "reset", "schedule"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = MainSettings()
    if args.command == "init":
        print(f"demo data: {init(settings)}")
    elif args.command == "reset":
        print(f"demo data reset: {reset(settings)}")
    else:
        stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        signal.signal(signal.SIGINT, lambda *_: stop.set())
        schedule(settings, wait=stop.wait)
    return 0


if __name__ == "__main__":
    sys.exit(main())
