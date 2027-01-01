"""The demo reset against Postgres (review findings 1 and 16): what visitors
made is gone, the seed is back, and the demo logins still work.

It rewrites every lot and mandate in the database, so point it only at a
throwaway one."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker

from apps.main_api.config import MainSettings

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


def _snapshot(factory) -> dict:
    """Every row of the tables a reset writes, to compare before and after."""
    from apps.main_api.db import models as m

    tables = (m.Lot, m.Bid, m.BidProposal, m.Mandate, m.CommercialBuyerReview, m.BuyerPreference,
              m.PushSubscription, m.User, m.Prediction)
    with factory() as session:
        return {t.__tablename__: sorted(session.execute(select(t.__table__)).all(), key=lambda row: row.id
                                        if hasattr(row, "id") else row.buyer_id) for t in tables}


def _visited_demo(now):
    """A reset demo that a visitor has used: a mandate and a bid, both on seeded lots."""
    from apps.main_api.db.lot_repository import SqlLandingPointRepository
    from apps.main_api.db.models import Bid, Mandate
    from apps.main_api.services.demo_data import reset_demo
    from apps.main_api.services.landing_points import seed_demo_landing_points

    factory = sessionmaker(bind=create_engine(os.environ["PELAGIS_DATABASE_URL"]), expire_on_commit=False)
    seed_demo_landing_points(SqlLandingPointRepository(factory))
    reset_demo(factory, now)
    with factory() as session:
        session.add(Mandate(id="mandate_visitor", buyer_id="buyer_dewi", species_id="species_tenggiri",
                            target_kg=Decimal("10"), max_price_per_kg=Decimal("90000"),
                            budget_total=Decimal("900000"), deadline=now + timedelta(days=1), status="active",
                            instruction_text="visitor"))
        session.add(Bid(id="bid_visitor", lot_id="demo_lot_1", buyer_id="buyer_visitor",
                        amount_per_kg=Decimal("99000"), created_at=now))
        session.commit()
    return factory


@pytest.mark.parametrize("target,error", [
    ("scripts.seed_demo_lots.seed_marketplace", RuntimeError("fails right after the deletes")),
    ("scripts.seed_agent_demo._bid", RuntimeError("fails halfway through the seed")),
    ("scripts.seed_agent_demo._bid", SystemExit("as the seed does for a missing species")),
])
def test_a_reset_that_fails_changes_nothing(monkeypatch, target, error):
    from apps.main_api.services.demo_data import reset_demo

    factory = _visited_demo(datetime.now(timezone.utc))
    before = _snapshot(factory)
    assert before["mandates"] and before["bids"] and before["lots"]

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(target, fail)
    with pytest.raises(type(error)):
        reset_demo(factory)
    assert _snapshot(factory) == before


def test_the_start_check_refills_only_when_every_demo_lot_has_ended():
    from apps.main_api.db.models import Bid, Lot, Mandate
    from scripts.demo_data import ensure_open_lots

    now = datetime.now(timezone.utc)
    factory = _visited_demo(now)
    settings = MainSettings(_env_file=None, database_url=os.environ["PELAGIS_DATABASE_URL"], demo_data=True)

    before = _snapshot(factory)
    assert ensure_open_lots(settings) == "kept" and _snapshot(factory) == before

    with factory() as session:
        session.execute(update(Lot).where(Lot.status == "active").values(auction_ends_at=now - timedelta(minutes=1)))
        # One published by hand: still open, but not a demo lot.
        seeded = session.get(Lot, "demo_lot_1")
        session.add(Lot(**{c.name: getattr(seeded, c.name) for c in Lot.__table__.columns
                           if c.name not in {"id", "public_slug", "auction_ends_at", "batch_index", "batch_size"}}, batch_index=2, batch_size=2,
                        id="lot_by_hand", public_slug="lot-by-hand", auction_ends_at=now + timedelta(hours=5)))
        session.commit()
    # Ended but still marked active: nothing has read the marketplace since.
    assert ensure_open_lots(settings) == "seeded"
    with factory() as session:
        opened = session.scalars(select(Lot).where(Lot.status == "active", Lot.auction_ends_at > now)).all()
        assert len(opened) == 18 + 1 and session.get(Lot, "lot_by_hand") is not None
        assert session.get(Mandate, "mandate_visitor") is not None  # the visitor's mandate stays
        assert session.get(Bid, "bid_visitor") is None  # its bid went with the lot that ended
    assert ensure_open_lots(settings) == "kept"
