"""The demo deployment's seed state, and putting it back (review findings 1, 16).

A demo deployment (PELAGIS_DEMO_DATA=1) publishes two shared logins and
synthetic lots. Anyone can sign in and change them, so the deployment is put
back to its seed state every night (scripts/demo_data.py schedule) and on
request from the demo panel (POST /api/v1/demo/reset).

Seed state: the two demo accounts, the demo marketplace lots
(scripts/seed_demo_lots.py) and the agent demo lots (scripts/seed_agent_demo.py),
and nothing else that a visitor can create: no mandates, proposals, bids,
reviews, preferences or extra accounts. The taxonomy, knowledge cards,
predictions and uploaded photos are left alone.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import delete
from sqlalchemy.orm import Session

from apps.main_api.db.models import BidProposal, BuyerPreference, Mandate, PushSubscription, User
from apps.main_api.services.session import DEMO_USERS, seed_demo_users

DEMO_USER_IDS = tuple(u["id"] for u in DEMO_USERS)


def reset_demo(session_factory: Callable[[], Session], now: datetime | None = None) -> dict:
    """Clear what visitors made and seed the demo again, in one transaction: if
    any of it fails, all of the old data is still there."""
    from apps.main_api.db.user_repository import SqlUserRepository
    from scripts.seed_agent_demo import seed as seed_agent_lots
    from scripts.seed_demo_lots import seed_marketplace

    now = now or datetime.now(timezone.utc)
    with session_factory() as session:
        # Proposals point at bids and mandates; runs, events, steps and
        # substitutes cascade from the mandate.
        proposals = session.execute(delete(BidProposal)).rowcount or 0
        mandates = session.execute(delete(Mandate)).rowcount or 0
        session.execute(delete(BuyerPreference))
        # A presenter's own devices keep their push subscription.
        session.execute(delete(PushSubscription).where(PushSubscription.buyer_id.not_in(DEMO_USER_IDS)))
        accounts = session.execute(delete(User).where(User.id.not_in(DEMO_USER_IDS))).rowcount or 0
        marketplace = seed_marketplace(session, now, reset=True)
        session.flush()
        agent = seed_agent_lots(session, now)  # commits
    # Afterwards and on its own: it only adds a demo account that is missing.
    seed_demo_users(SqlUserRepository(session_factory))
    return {"mandates": mandates, "proposals": proposals, "accounts_removed": accounts,
            "lots": len(marketplace["slugs"]) + agent["live"] + agent["history"]}
