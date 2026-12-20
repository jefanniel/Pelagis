"""The demo reset against Postgres (review findings 1 and 16): what visitors
made is gone, the seed is back, and the demo logins still work.

It rewrites every lot and mandate in the database, so point it only at a
throwaway one."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("PELAGIS_DATABASE_URL"), reason="needs PELAGIS_DATABASE_URL"),
]


def test_reset_puts_the_demo_back_to_its_seed_state():
    from apps.main_api.db.models import Bid, BuyerPreference, Lot, Mandate, PushSubscription, User
    from apps.main_api.db.user_repository import SqlUserRepository
    from apps.main_api.services.demo_data import reset_demo
    from apps.main_api.services.landing_points import seed_demo_landing_points
    from apps.main_api.db.lot_repository import SqlLandingPointRepository
    from apps.main_api.services.session import hash_password, verify_password
    from apps.main_api.services.session import UserRecord

    engine = create_engine(os.environ["PELAGIS_DATABASE_URL"])
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    seed_demo_landing_points(SqlLandingPointRepository(factory))
    now = datetime.now(timezone.utc)
    reset_demo(factory, now)

    # A visitor's afternoon: an account, a mandate, a bid, preferences, push.
    users = SqlUserRepository(factory)
    if users.get_by_username("visitor_01") is None:
        users.create(UserRecord(id="buyer_visitor", username="visitor_01", display_name="Visitor", role="buyer",
                                password_hash=hash_password("visitor pw")))
    with factory() as session:
        lot = session.scalars(select(Lot).where(Lot.status == "active").order_by(Lot.id)).first()
        session.add(Mandate(id="mandate_visitor", buyer_id="buyer_dewi", species_id=lot.species_id,
                            target_kg=Decimal("10"), max_price_per_kg=Decimal("90000"),
                            budget_total=Decimal("900000"), deadline=now + timedelta(days=1), status="active",
                            instruction_text="visitor"))
        session.add(Bid(id="bid_visitor", lot_id=lot.id, buyer_id="buyer_visitor",
                        amount_per_kg=Decimal("99000"), created_at=now))
        session.add(BuyerPreference(buyer_id="buyer_visitor", business_type="x", intended_uses=[],
                                    characteristics=[], latitude=0.0, longitude=0.0))
        session.add(PushSubscription(id="push_visitor", buyer_id="buyer_visitor",
                                     endpoint="https://push.invalid/visitor", keys={}))
        session.add(PushSubscription(id="push_dewi", buyer_id="buyer_dewi",
                                     endpoint="https://push.invalid/dewi", keys={}))
        session.commit()
        seeded_lots = session.scalar(select(func.count()).select_from(Lot))

    result = reset_demo(factory)

    with factory() as session:
        assert session.get(Mandate, "mandate_visitor") is None
        assert session.get(Bid, "bid_visitor") is None
        assert session.get(BuyerPreference, "buyer_visitor") is None
        assert session.get(PushSubscription, "push_visitor") is None
        assert session.get(PushSubscription, "push_dewi") is not None  # the presenter's device stays
        assert session.get(User, "buyer_visitor") is None
        assert session.scalar(select(func.count()).select_from(Lot)) == seeded_lots == result["lots"]
        assert session.scalar(select(func.count()).select_from(Mandate)) == 0
        session.delete(session.get(PushSubscription, "push_dewi"))
        session.commit()
    assert verify_password("demo", users.get_by_username("dewi").password_hash)
    assert verify_password("demo", users.get_by_username("rian").password_hash)


def test_every_demo_species_stays_open_until_the_next_daily_reset():
    from apps.main_api.db.lot_repository import SqlLandingPointRepository
    from apps.main_api.db.models import Lot
    from apps.main_api.services.demo_data import reset_demo
    from apps.main_api.services.landing_points import seed_demo_landing_points

    factory = sessionmaker(bind=create_engine(os.environ["PELAGIS_DATABASE_URL"]), expire_on_commit=False)
    seed_demo_landing_points(SqlLandingPointRepository(factory))
    now = datetime.now(timezone.utc)
    reset_demo(factory, now)
    with factory() as session:
        lots = session.scalars(select(Lot)).all()
    live = [lot for lot in lots if lot.status == "active"]
    assert live and all(now + timedelta(hours=25) <= lot.auction_ends_at <= now + timedelta(hours=48) for lot in live)
    # The price history stays closed, or the agent has no market price to quote.
    history = [lot for lot in lots if lot.id.startswith("demo_agent_lot_hist_")]
    assert len(history) == 7 and all(lot.status == "allocated" and lot.auction_ends_at < now for lot in history)
