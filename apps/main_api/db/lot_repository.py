"""SQL lot/bid store. Bid placement locks the lot row so concurrent equal bids cannot both win."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.main_api.contracts import BidRecord, LandingPointRecord, LotRecord
from apps.main_api.db.models import AgentEvent, Bid, BidProposal, LandingPoint, Lot, Mandate, MandateSubstitute
from apps.main_api.errors import (
    BidOutbid,
    LotAlreadyPublished,
    LotClosed,
    LotNotAllocatable,
    LotNotFound,
)


class SqlLotRepository:
    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    def create(self, lot: LotRecord) -> LotRecord:
        return self.create_many([lot])[0]

    def create_many(self, lots: list[LotRecord]) -> list[LotRecord]:
        """One transaction: a batch is published whole or not at all."""
        with self._session_factory() as session:
            session.add_all([self._to_row(lot) for lot in lots])
            _write_new_lot_events(session, lots)
            try:
                session.commit()
            except IntegrityError as exc:
                # The service pre-checks, so reaching here means two publishes
                # raced. Same domain error either way, never a 500.
                session.rollback()
                if "uq_lots_prediction_batch" not in str(exc.orig):
                    raise
                raise LotAlreadyPublished(lots[0].prediction_id) from exc
        return lots

    @staticmethod
    def _to_row(lot: LotRecord) -> Lot:
        return Lot(
            id=lot.id,
            prediction_id=lot.prediction_id,
            operator_id=lot.operator_id,
            species_id=lot.species_id,
            landing_point_id=lot.landing_point_id,
            quantity_kg=lot.quantity_kg,
            size_category=lot.size_category,
            starting_price_per_kg=lot.starting_price_per_kg,
            status=lot.status,
            auction_starts_at=lot.auction_starts_at,
            auction_ends_at=lot.auction_ends_at,
            knowledge_snapshot=lot.knowledge_snapshot,
            public_slug=lot.public_slug,
            allocated_buyer_id=lot.allocated_buyer_id,
            seller_fisher_group=lot.seller_fisher_group,
            batch_index=lot.batch_index,
            batch_size=lot.batch_size,
            landed_at=lot.landed_at,
        )

    def get(self, lot_id: str) -> LotRecord | None:
        with self._session_factory() as session:
            return self._to_lot(session.get(Lot, lot_id))

    def get_by_slug(self, public_slug: str) -> LotRecord | None:
        with self._session_factory() as session:
            row = session.scalar(select(Lot).where(Lot.public_slug == public_slug))
            return self._to_lot(row)

    def get_by_prediction(self, prediction_id: str) -> LotRecord | None:
        with self._session_factory() as session:
            # The first lot of the batch: a catch publishes as lots 1..N.
            row = session.scalar(
                select(Lot).where(Lot.prediction_id == prediction_id).order_by(Lot.batch_index).limit(1)
            )
            return self._to_lot(row)

    def all(self) -> list[LotRecord]:
        with self._session_factory() as session:
            rows = session.scalars(select(Lot).order_by(Lot.created_at.desc())).all()
            return [self._to_lot(row) for row in rows]

    def close_expired(self, now: datetime | None = None) -> int:
        """Close every active lot whose auction has ended; returns how many.

        Nothing else would: there is no sweeper process, and a lot's status
        otherwise only changes inside place_bid and allocate. Readers call this
        first, so a lot past its end is never listed, searched or recommended
        as live. One indexed UPDATE, and a no-op when nothing has expired.
        """
        clock = now or datetime.now(timezone.utc)
        with self._session_factory() as session:
            result = session.execute(
                update(Lot)
                .where(Lot.status == "active", Lot.auction_ends_at <= clock)
                .values(status="closed")
            )
            session.commit()
            return result.rowcount or 0

    def highest(self, lot_id: str) -> Decimal | None:
        with self._session_factory() as session:
            return session.scalar(select(func.max(Bid.amount_per_kg)).where(Bid.lot_id == lot_id))

    def list_bids(self, lot_id: str) -> list[BidRecord]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(Bid).where(Bid.lot_id == lot_id).order_by(Bid.created_at.desc())
            ).all()
            return [self._to_bid(row) for row in rows]

    def place_bid(
        self,
        lot_id: str,
        buyer_id: str,
        amount_per_kg: Decimal,
        now: datetime | None = None,
    ) -> BidRecord:
        with self._session_factory() as session:
            try:
                bid = _place_bid_in(session, lot_id, buyer_id, amount_per_kg, now=now)
            except LotClosed:
                # _place_bid_in marks an active lot past its end as closed
                # before refusing; keep that, as this method always has.
                session.commit()
                raise
            session.commit()
            session.refresh(bid)
            return self._to_bid(bid)

    def close(self, lot_id: str) -> LotRecord:
        with self._session_factory() as session:
            lot = session.execute(select(Lot).where(Lot.id == lot_id).with_for_update()).scalar_one_or_none()
            if lot is None:
                raise LotNotFound(lot_id)
            if lot.status == "allocated":
                raise LotNotAllocatable(lot_id, "allocated lot cannot be closed")
            if lot.status != "closed":
                lot.status = "closed"
                session.commit()
                session.refresh(lot)
            return self._to_lot(lot)

    def allocate(self, lot_id: str, now: datetime | None = None) -> LotRecord:
        clock = now or datetime.now(timezone.utc)
        with self._session_factory() as session:
            lot = session.execute(select(Lot).where(Lot.id == lot_id).with_for_update()).scalar_one_or_none()
            if lot is None:
                raise LotNotFound(lot_id)
            if lot.status == "allocated":
                return self._to_lot(lot)
            if lot.status == "active" and clock >= lot.auction_ends_at:
                lot.status = "closed"
            if lot.status != "closed":
                raise LotNotAllocatable(lot_id, "allocation requires a closed lot")
            winner = session.scalar(
                select(Bid).where(Bid.lot_id == lot_id).order_by(Bid.amount_per_kg.desc(), Bid.created_at.asc())
            )
            if winner is None:
                raise LotNotAllocatable(lot_id, "closed lot has no bids")
            lot.allocated_buyer_id = winner.buyer_id
            lot.status = "allocated"
            session.flush()
            from apps.main_api.db.agent_repository import complete_fulfilled_mandates

            complete_fulfilled_mandates(session, lot_id, winner.buyer_id, clock)
            session.commit()
            session.refresh(lot)
            return self._to_lot(lot)

    @staticmethod
    def _to_lot(row: Lot | None) -> LotRecord | None:
        if row is None:
            return None
        return LotRecord(
            id=row.id,
            prediction_id=row.prediction_id,
            operator_id=row.operator_id,
            species_id=row.species_id,
            landing_point_id=row.landing_point_id,
            quantity_kg=Decimal(row.quantity_kg),
            size_category=row.size_category,
            starting_price_per_kg=Decimal(row.starting_price_per_kg),
            status=row.status,
            auction_starts_at=row.auction_starts_at,
            auction_ends_at=row.auction_ends_at,
            public_slug=row.public_slug,
            knowledge_snapshot=row.knowledge_snapshot,
            allocated_buyer_id=row.allocated_buyer_id,
            seller_fisher_group=row.seller_fisher_group,
            batch_index=row.batch_index,
            batch_size=row.batch_size,
            landed_at=row.landed_at,
        )

    @staticmethod
    def _to_bid(row: Bid) -> BidRecord:
        return BidRecord(
            id=row.id,
            lot_id=row.lot_id,
            buyer_id=row.buyer_id,
            amount_per_kg=Decimal(row.amount_per_kg),
            created_at=row.created_at,
        )


class SqlLandingPointRepository:
    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    def get(self, landing_point_id: str) -> LandingPointRecord | None:
        with self._session_factory() as session:
            row = session.get(LandingPoint, landing_point_id)
            if row is None:
                return None
            return LandingPointRecord(
                id=row.id, name=row.name, latitude=row.latitude, longitude=row.longitude
            )

    def all(self) -> list[LandingPointRecord]:
        with self._session_factory() as session:
            rows = session.scalars(select(LandingPoint)).all()
            return [
                LandingPointRecord(id=row.id, name=row.name, latitude=row.latitude, longitude=row.longitude)
                for row in rows
            ]

    def upsert(self, point: LandingPointRecord) -> LandingPointRecord:
        with self._session_factory() as session:
            row = session.get(LandingPoint, point.id)
            if row is None:
                session.add(
                    LandingPoint(
                        id=point.id,
                        name=point.name,
                        latitude=point.latitude,
                        longitude=point.longitude,
                    )
                )
            else:
                row.name = point.name
                row.latitude = point.latitude
                row.longitude = point.longitude
            session.commit()
        return point


def _place_bid_in(
    session: Session,
    lot_id: str,
    buyer_id: str,
    amount_per_kg: Decimal,
    now: datetime | None = None,
) -> Bid:
    """Place a bid inside the caller's transaction. Flushes, never commits.

    The bid-proposal approval endpoint claims the proposal, rechecks it and
    places the bid in one transaction, so the bid rules live here and both it
    and `place_bid` use them. Locks the lot row: concurrent bids on one lot are
    serialised, so two equal bids cannot both be accepted.

    On LotClosed for an active lot past its end, the lot has been marked
    closed in the session; the caller decides whether to commit that.

    When the bid takes the lead from another buyer whose active mandate has a
    placed proposal on this lot, an `outbid` event is written in the same
    transaction, so the agent hears about it exactly when the bid exists.
    """
    clock = now or datetime.now(timezone.utc)
    lot = session.execute(select(Lot).where(Lot.id == lot_id).with_for_update()).scalar_one_or_none()
    if lot is None:
        raise LotNotFound(lot_id)
    if lot.status != "active" or clock >= lot.auction_ends_at:
        if lot.status == "active":
            lot.status = "closed"
            session.flush()
        raise LotClosed(lot_id)
    # The current leader by the rule allocate() uses: highest amount, earliest on a tie.
    leader = session.execute(
        select(Bid.buyer_id, Bid.amount_per_kg)
        .where(Bid.lot_id == lot_id)
        .order_by(Bid.amount_per_kg.desc(), Bid.created_at.asc())
        .limit(1)
    ).first()
    if leader is not None:
        if amount_per_kg <= leader.amount_per_kg:
            raise BidOutbid(Decimal(leader.amount_per_kg))
    elif amount_per_kg < lot.starting_price_per_kg:
        raise BidOutbid(Decimal(lot.starting_price_per_kg), "bid must be at least the starting price")
    bid = Bid(
        id=uuid4().hex,
        lot_id=lot_id,
        buyer_id=buyer_id,
        amount_per_kg=amount_per_kg,
        # Stamped now that the lock is held. The column default, now(),
        # is when the transaction began, before it waited on the lock,
        # so a later, higher bid could be dated before the one it beat.
        created_at=func.clock_timestamp(),
    )
    session.add(bid)
    if leader is not None and leader.buyer_id != buyer_id:
        _write_outbid_events(session, lot_id, leader.buyer_id, leader.amount_per_kg, amount_per_kg)
    session.flush()
    return bid


def _write_new_lot_events(session: Session, lots: list[LotRecord]) -> None:
    """Outbox, same transaction as the publish (plan decision 4): one `new_lot`
    event per active mandate wanting any of these species, carrying the lot ids."""
    by_species: dict[str, list[str]] = {}
    for lot in lots:
        if lot.status == "active":
            by_species.setdefault(lot.species_id, []).append(lot.id)
    if not by_species:
        return
    species = list(by_species)
    rows = session.execute(
        select(Mandate.id, Mandate.species_id).where(Mandate.status == "active", Mandate.species_id.in_(species))
        .union_all(
            select(MandateSubstitute.mandate_id, MandateSubstitute.species_id)
            .join(Mandate, Mandate.id == MandateSubstitute.mandate_id)
            .where(Mandate.status == "active", MandateSubstitute.species_id.in_(species))
        )
    ).all()
    wanted: dict[str, list[str]] = {}
    for mandate_id, species_id in rows:
        wanted.setdefault(mandate_id, []).extend(by_species[species_id])
    for mandate_id, lot_ids in sorted(wanted.items()):
        session.add(AgentEvent(id=uuid4().hex, mandate_id=mandate_id, type="new_lot",
                               payload={"lot_ids": sorted(set(lot_ids))}))


def _write_outbid_events(
    session: Session, lot_id: str, previous_leader: str, previous_amount: Decimal, new_amount: Decimal
) -> None:
    """One `outbid` event per active mandate of the previous leader that placed a bid on this lot."""
    mandate_ids = session.scalars(
        select(Mandate.id)
        .join(BidProposal, BidProposal.mandate_id == Mandate.id)
        .where(
            Mandate.buyer_id == previous_leader,
            Mandate.status == "active",
            BidProposal.lot_id == lot_id,
            BidProposal.status == "placed",
        )
        .distinct()
    ).all()
    for mandate_id in mandate_ids:
        session.add(AgentEvent(
            id=uuid4().hex,
            mandate_id=mandate_id,
            type="outbid",
            payload={"lot_id": lot_id, "previous_amount_per_kg": str(previous_amount),
                     "new_amount_per_kg": str(new_amount)},
        ))
