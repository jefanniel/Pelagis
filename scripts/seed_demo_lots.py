"""Seed a demonstrable marketplace: a handful of live lots across species and landing points.

A fresh database has taxonomy and landing points but no lots, so /marketplace
renders its empty state and nothing downstream of it can be exercised by hand.
This creates enough lots to show filtering, sizes, price spread, closing-soon
countdowns, and an already-allocated lot that a buyer can review.

Also clears rows left behind when the pytest suite is pointed at a development
database instead of a throwaway one. Those tests use synthetic labels like
`race_tenggiri`, which otherwise show up in the UI as real commodities.

Every id is prefixed `demo_` so this is repeatable and so a demo row can never
be mistaken for a real listing.

Usage: PELAGIS_DATABASE_URL=... python -m scripts.seed_demo_lots [--reset] [--keep-test-rows]
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete, select

from apps.main_api.config import MainSettings
from apps.main_api.db.models import (
    Bid,
    BidProposal,
    CommercialBuyerReview,
    LandingPoint,
    Lot,
    Prediction,
)
from apps.main_api.db.session import session_factory
from apps.main_api.services.reference_cards import reference_card

DEMO_PREFIX = "demo_"
# scripts/seed_agent_demo.py owns these; this seed leaves them alone.
AGENT_DEMO_PREFIX = "demo_agent_"
# The seeded demo logins from apps/main_api/services/session.py. Inventing ids
# here would leave these lots invisible to the operator's own listings page and
# would keep the review form from ever appearing for the buyer who won a lot.
DEMO_OPERATOR = "op_rian"
DEMO_BUYER = "buyer_dewi"

# Test fixtures leak into a development database when pytest is pointed at it.
# These are the synthetic labels the suite creates, matched on id.
TEST_ROW_MARKER = "_race_"

# (label, size, kg, price/kg, landing point, fisher group, hours until close)
#
# All eleven supported species now have catch photography, so every one can be
# seeded and the marketplace shows the full commodity range.
# The spread is deliberate: two species repeat at different sizes and prices so
# the filters and the sort have something to actually separate, and the closing
# windows are staggered so the countdowns do not all read the same.
# Every window is 25 to 48 h: a demo deployment resets once a day, and each lot
# must still be open when the next reset replaces it.
DEMO_LOTS = [
    ("tenggiri", "L", "120.000", "68000.00", "lp_muara_angke", "KUB Bahari Jaya", 27),
    ("tuna", "L", "240.000", "92000.00", "lp_cilacap", "KUB Samudra Biru", 30),
    ("kembung", "M", "310.000", "27000.00", "lp_muara_angke", "KUB Bahari Jaya", 25),
    ("kembung", "S", "180.000", "21000.00", "lp_karangsong", None, 38),
    ("bandeng", "M", "150.000", "32000.00", "lp_karangsong", "KUB Tambak Makmur", 47),
    ("gelama_bunga", "S", "85.000", "17500.00", "lp_cilacap", None, 35),
    ("gembolo", "M", "140.000", "23000.00", "lp_cilacap", "KUB Mina Sejahtera", 43),
    ("gulamah", "M", "165.000", "24500.00", "lp_muara_angke", "KUB Mina Sejahtera", 32),
    ("kuniran", "S", "260.000", "18500.00", "lp_muara_angke", None, 36),
    ("mujair", "M", "130.000", "26000.00", "lp_karangsong", "KUB Tambak Makmur", 41),
    ("senangin", "L", "95.000", "61000.00", "lp_cilacap", "KUB Samudra Biru", 31),
    # Same species as the allocated lot below, different fisherman and landing
    # point: reviews are keyed to the species, so a review earned on that lot
    # has to surface here too. Without this pair there is nothing to show it on.
    ("nila", "L", "175.000", "34000.00", "lp_muara_angke", "KUB Bahari Jaya", 29),
]

# One lot already won, so the review flow has something to attach to.
ALLOCATED_LOT = ("nila", "M", "200.000", "29000.00", "lp_karangsong", "KUB Tambak Makmur")

# A snapshot per species, so the knowledge panel and the buyer-preference
# matching have something to work on without the generation service running.
# Built by the same function that gives a lot its card when generation is
# unavailable at publish time, so it carries the same sample-data limitation
# and no sources: an unlabelled synthetic card would be indistinguishable from
# a retrieved one, and the whole point of the panel is that its claims are traceable.
def _snapshot(label, common_name, scientific_name, taxonomy_status):
    """The reference-notes card, or None for a species with nothing written."""
    return reference_card(label, common_name=common_name, scientific_name=scientific_name,
                          taxonomy_status=taxonomy_status)


def _purge_test_rows(session) -> int:
    """Drop the synthetic rows pytest leaves behind. Only ever touches ids containing `_race_`."""
    from apps.main_api.db.models import FishSpecies

    lot_ids = [
        row[0]
        for row in session.execute(select(Lot.id).where(Lot.id.contains(TEST_ROW_MARKER)))
    ]
    removed = 0
    if lot_ids:
        removed += session.execute(delete(Bid).where(Bid.lot_id.in_(lot_ids))).rowcount or 0
        removed += session.execute(delete(Lot).where(Lot.id.in_(lot_ids))).rowcount or 0

    # Order matters: lots reference predictions, species, and landing points.
    for model in (Prediction, LandingPoint, FishSpecies):
        stmt = delete(model).where(model.id.contains(TEST_ROW_MARKER))
        removed += session.execute(stmt).rowcount or 0
    return removed


def _clear_demo_rows(session) -> int:
    """Drop the previous seed so a species dropped from the set cannot linger."""
    lot_ids = [
        row[0]
        for row in session.execute(
            select(Lot.id).where(Lot.id.startswith(DEMO_PREFIX), ~Lot.id.startswith(AGENT_DEMO_PREFIX))
        )
    ]
    removed = 0
    if lot_ids:
        # Agent proposals, reviews and bids reference the lot, so they go first.
        removed += session.execute(delete(BidProposal).where(BidProposal.lot_id.in_(lot_ids))).rowcount or 0
        removed += (
            session.execute(
                delete(CommercialBuyerReview).where(CommercialBuyerReview.lot_id.in_(lot_ids))
            ).rowcount
            or 0
        )
        removed += session.execute(delete(Bid).where(Bid.lot_id.in_(lot_ids))).rowcount or 0
        removed += session.execute(delete(Lot).where(Lot.id.in_(lot_ids))).rowcount or 0
    # Predictions are deliberately left alone. They are upserted on every run,
    # and a lot published by hand through the API can reference one, so deleting
    # them by prefix trips the lots foreign key.
    return removed


def _clear_all_lots(session) -> int:
    """Clear every lot, not just the seeded ones.

    The PRD walkthrough publishes a real lot on each run, so a development
    database collects one more allocated Tenggiri every time the e2e suite is
    run and the operator's list stops being readable.
    """
    # Agent bid proposals point at lots and bids. Mandates and their history
    # stay; their proposals on cleared lots go.
    removed = session.execute(delete(BidProposal).where(BidProposal.lot_id.is_not(None))).rowcount or 0
    removed += session.execute(delete(CommercialBuyerReview)).rowcount or 0
    removed += session.execute(delete(Bid)).rowcount or 0
    removed += session.execute(delete(Lot)).rowcount or 0
    return removed


def _species(session, label: str):
    from apps.main_api.db.models import FishSpecies

    found = session.execute(
        select(FishSpecies).where(FishSpecies.normalized_label == label)
    ).scalar_one_or_none()
    if found is None:
        raise SystemExit(
            f"species '{label}' is not seeded. Run `python -m scripts.seed_taxonomy` first."
        )
    return found


def _write_lot(session, now, index, spec, *, allocated=False):
    label, size, kg, price, landing_point, group = spec[:6]
    hours = 0 if allocated else spec[6]
    slug = f"{DEMO_PREFIX}{label}-{size.lower()}-{index}"
    prediction_id = f"{DEMO_PREFIX}pred_{index}"
    species = _species(session, label)
    species_id = species.id

    session.merge(
        Prediction(
            id=prediction_id,
            image_reference=f"demo/{label}.jpg",
            predicted_species_id=species_id,
            confidence=0.0,
            top_candidates=[],
            # Not a model output: nothing was inferred for a seeded row.
            model_version="demo-fixture",
            verification_status="confirmed",
            verified_species_id=species_id,
        )
    )
    session.merge(
        Lot(
            id=f"{DEMO_PREFIX}lot_{index}",
            prediction_id=prediction_id,
            operator_id=DEMO_OPERATOR,
            species_id=species_id,
            landing_point_id=landing_point,
            quantity_kg=Decimal(kg),
            size_category=size,
            starting_price_per_kg=Decimal(price),
            status="allocated" if allocated else "active",
            auction_starts_at=now - timedelta(hours=2),
            auction_ends_at=now - timedelta(hours=1) if allocated else now + timedelta(hours=hours),
            knowledge_snapshot=_snapshot(
                label, species.common_name_id, species.scientific_name, species.taxonomy_status
            ),
            public_slug=slug,
            allocated_buyer_id=DEMO_BUYER if allocated else None,
            seller_fisher_group=group,
        )
    )
    return slug


def seed_marketplace(session, now: datetime, *, reset: bool, purge_test_rows: bool = True) -> dict:
    """Write the demo lots (and the review on the allocated one) in `session`,
    without committing. `reset` clears every lot first; otherwise only the
    previous demo seed. Also used by the demo reset (services/demo_data.py)."""
    removed_test = _purge_test_rows(session) if purge_test_rows else 0
    cleared = _clear_all_lots(session) if reset else _clear_demo_rows(session)
    slugs = [_write_lot(session, now, i, spec) for i, spec in enumerate(DEMO_LOTS, start=1)]
    allocated_index = len(DEMO_LOTS) + 1
    slugs.append(_write_lot(session, now, allocated_index, ALLOCATED_LOT, allocated=True))

    # A review on the allocated lot. Reviews are keyed to the species, so
    # this also appears on the other fisherman's lot of the same fish, which
    # is the whole point of the feature and is invisible with no rows.
    session.merge(
        CommercialBuyerReview(
            id=f"{DEMO_PREFIX}review_1",
            lot_id=f"{DEMO_PREFIX}lot_{allocated_index}",
            species_id=_species(session, ALLOCATED_LOT[0]).id,
            buyer_id=DEMO_BUYER,
            actual_use="Fillet for catering",
            processing_suitability=4,
            substitute_acceptance=True,
            comment="Even sizes, and the bones come away easily.",
        )
    )
    return {"removed_test_rows": removed_test, "cleared": cleared, "slugs": slugs}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--keep-test-rows",
        action="store_true",
        help="leave pytest's synthetic rows in place",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="clear every lot first, including ones published by hand or by the e2e walkthrough",
    )
    args = parser.parse_args()

    # Passed in, not called at import: the auction windows must be relative to
    # the moment of seeding or every countdown seeds already-expired.
    now = datetime.now(timezone.utc)

    settings = MainSettings()
    with session_factory(settings)() as session:
        result = seed_marketplace(session, now, reset=args.reset, purge_test_rows=not args.keep_test_rows)
        session.commit()
    if not args.keep_test_rows:
        print(f"removed {result['removed_test_rows']} row(s) left by the test suite")
    print(f"{'reset: cleared' if args.reset else 'cleared'} {result['cleared']} row(s)"
          f"{' across every lot' if args.reset else ' from the previous demo seed'}")
    slugs = result["slugs"]

    print(f"seeded {len(slugs)} demo lots ({len(DEMO_LOTS)} live, 1 allocated to {DEMO_BUYER})")
    print("Values are illustrative. Not real catch data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
