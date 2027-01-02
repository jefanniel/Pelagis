"""SQL store for the buyer agent: mandates, events, runs, proposals, and the
lot, bid, card and review reads the agent's tools make.

Every method is its own short transaction. Nothing here holds a transaction
open across a model call (docs/agent-plan.md decisions 2 and 3).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable
from uuid import uuid4

from sqlalchemy import delete, func, or_, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.main_api.agent.accounting import mandate_status
from apps.main_api.agent.approval import (
    Decision,
    ProposalNotFound,
    ProposalNotPending,
    recheck_bid,
    recheck_substitute,
    rupiah,
)
from apps.main_api.agent.records import (
    BidView,
    TRANSITIONS,
    DuplicateProposal,
    EventRecord,
    MandateNotActive,
    MandateTransitionInvalid,
    LotView,
    MandateRecord,
    ProposalRecord,
    ReviewView,
    RunRecord,
    SpeciesView,
    StepRecord,
    TouchedLot,
)
from apps.main_api.db.models import (
    AgentEvent,
    AgentRun,
    AgentStep,
    Bid,
    BidProposal,
    CommercialBuyerReview,
    FishSpecies,
    LandingPoint,
    Lot,
    Mandate,
    MandateSubstitute,
    PushSubscription,
)
from apps.main_api.agent.push import Subscription
from apps.main_api.errors import BidOutbid, LotClosed

logger = logging.getLogger(__name__)


def _leader_lateral():
    """The lot's leading bid by the allocation rule: highest, earliest on a tie."""
    return (
        select(Bid.buyer_id.label("leader_buyer_id"), Bid.amount_per_kg.label("highest_per_kg"))
        .where(Bid.lot_id == Lot.id)
        .order_by(Bid.amount_per_kg.desc(), Bid.created_at.asc())
        .limit(1)
        .lateral("leader")
    )


def _read(now: datetime | Callable[[], datetime]) -> datetime:
    return now() if callable(now) else now


# Queries that take the caller's session, so the approval transaction reads
# exactly what the tools read, under its own locks.

def _q_counted_runs(session: Session, mandate_id: str) -> int:
    return session.scalar(
        select(func.count()).select_from(AgentRun)
        .where(AgentRun.mandate_id == mandate_id, AgentRun.status != "skipped_by_gate",
               # A provider failure does not use a turn: retries and the buyer notice cap it.
               or_(AgentRun.failure_kind.is_(None), AgentRun.failure_kind != "provider"))
    ) or 0


def _q_touched(session: Session, mandate_id: str, buyer_id: str) -> list[TouchedLot]:
    """Lots this mandate holds: it placed a bid there, and of the buyer's agent-placed
    bids on the lot, the latest (the highest, since each must beat the last) is this
    mandate's. A lot another of the buyer's mandates bid on later belongs to that one.
    A manual raise has no proposal behind it, so the lot stays with the mandate that
    placed last."""
    leader = _leader_lateral()
    holder = (
        select(BidProposal.mandate_id)
        .join(Bid, Bid.id == BidProposal.placed_bid_id)
        .where(BidProposal.lot_id == Lot.id, BidProposal.buyer_id == buyer_id, BidProposal.status == "placed")
        .order_by(Bid.amount_per_kg.desc(), Bid.created_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    placed = select(BidProposal.lot_id).where(BidProposal.mandate_id == mandate_id, BidProposal.status == "placed")
    own_max = (
        select(func.max(Bid.amount_per_kg)).where(Bid.lot_id == Lot.id, Bid.buyer_id == buyer_id).scalar_subquery()
    )
    rows = session.execute(
        select(Lot, leader.c.leader_buyer_id, own_max.label("own_max")).outerjoin(leader, true())
        .where(Lot.id.in_(placed), holder == mandate_id)
    ).all()
    return [
        TouchedLot(
            lot_id=lot.id, quantity_kg=Decimal(lot.quantity_kg), status=lot.status,
            auction_ends_at=lot.auction_ends_at, allocated_buyer_id=lot.allocated_buyer_id,
            leader_buyer_id=leader_id, buyer_max_bid=None if mine is None else Decimal(mine),
        )
        for lot, leader_id, mine in rows
    ]


def _q_proposals(session: Session, mandate_id: str) -> list[ProposalRecord]:
    rows = session.scalars(
        select(BidProposal).where(BidProposal.mandate_id == mandate_id).order_by(BidProposal.created_at)
    ).all()
    return [_proposal(row) for row in rows]


def _q_lot_view(session: Session, lot_id: str) -> LotView | None:
    leader = _leader_lateral()
    row = session.execute(
        select(Lot, LandingPoint.name, leader.c.leader_buyer_id, leader.c.highest_per_kg)
        .join(LandingPoint, LandingPoint.id == Lot.landing_point_id)
        .outerjoin(leader, true())
        .where(Lot.id == lot_id)
    ).first()
    return None if row is None else _lot_view(*row)


def _q_fulfilled(session: Session, mandate: MandateRecord, now: datetime) -> bool:
    """The target is won: allocated lots alone cover it (leading lots can still be outbid)."""
    status = mandate_status(mandate, _q_touched(session, mandate.id, mandate.buyer_id),
                            _q_proposals(session, mandate.id), _q_counted_runs(session, mandate.id), now)
    return status.kg_won >= mandate.target_kg


def complete_fulfilled_mandates(session: Session, lot_id: str, buyer_id: str, now: datetime) -> list[str]:
    """Called inside the allocation transaction: a mandate whose won kilos now reach
    its target becomes `completed` at once, instead of waiting for an event that
    may never come and then expiring at its deadline."""
    ids = session.scalars(
        select(Mandate.id).join(BidProposal, BidProposal.mandate_id == Mandate.id)
        .where(BidProposal.lot_id == lot_id, BidProposal.status == "placed", Mandate.buyer_id == buyer_id,
               Mandate.status.in_(("active", "paused")))
        .distinct().order_by(Mandate.id)
    ).all()
    completed = []
    for mandate_id in ids:
        # This transaction already holds the lot, the reverse of approval's order
        # (mandate, then lot). A mandate another transaction holds is skipped, not
        # waited for; its deadline (expire_mandates, the gate) completes it instead.
        mandate = _q_mandate(session, mandate_id, lock=True, skip_locked=True)
        if mandate is None:
            continue
        if mandate.status in ("active", "paused") and _q_fulfilled(session, mandate, now):
            session.execute(update(Mandate).where(Mandate.id == mandate_id)
                            .values(status="completed", updated_at=now))
            completed.append(mandate_id)
    return completed


def _q_mandate(session: Session, mandate_id: str, *, lock: bool = False,
               skip_locked: bool = False) -> MandateRecord | None:
    """`lock` takes FOR NO KEY UPDATE: it serialises the writers of a mandate but
    lets outbox rows that reference it (outbid, new_lot events written inside a
    bid or a publish) insert without waiting.

    Lock order, everywhere: mandate, then its proposals, then the lot."""
    stmt = select(Mandate).where(Mandate.id == mandate_id)
    if lock:
        stmt = stmt.with_for_update(key_share=True, skip_locked=skip_locked)
    row = session.execute(stmt).scalar_one_or_none()
    if row is None:
        return None
    subs = session.scalars(
        select(MandateSubstitute.species_id).where(MandateSubstitute.mandate_id == mandate_id)
        .order_by(MandateSubstitute.species_id)
    ).all()
    return _mandate(row, tuple(subs))


class SqlAgentRepository:
    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    # --- mandates ---------------------------------------------------------

    def create_mandate(self, mandate: MandateRecord) -> MandateRecord:
        with self._session_factory() as session:
            session.add(Mandate(
                id=mandate.id, buyer_id=mandate.buyer_id, species_id=mandate.species_id,
                instruction_text=mandate.instruction_text, target_kg=mandate.target_kg,
                max_price_per_kg=mandate.max_price_per_kg, budget_total=mandate.budget_total,
                deadline=mandate.deadline, allow_substitutes=mandate.allow_substitutes,
                status=mandate.status, max_turns=mandate.max_turns, approved_at=mandate.approved_at,
            ))
            for species_id in mandate.substitute_species_ids:
                session.add(MandateSubstitute(mandate_id=mandate.id, species_id=species_id))
            session.commit()
        return self.get_mandate(mandate.id)

    def get_mandate(self, mandate_id: str) -> MandateRecord | None:
        with self._session_factory() as session:
            return _q_mandate(session, mandate_id)

    def list_mandates(self, buyer_id: str) -> list[MandateRecord]:
        with self._session_factory() as session:
            ids = session.scalars(select(Mandate.id).where(Mandate.buyer_id == buyer_id)
                                  .order_by(Mandate.created_at.desc())).all()
            return [_q_mandate(session, mandate_id) for mandate_id in ids]

    def transition_mandate(self, mandate_id: str, action: str, now: datetime) -> MandateRecord:
        """A buyer's approve/pause/resume/cancel: status change and its event in ONE transaction."""
        starts, to, event_type = TRANSITIONS[action]
        with self._session_factory() as session:
            row = session.execute(select(Mandate).where(Mandate.id == mandate_id)
                                  .with_for_update(key_share=True)).scalar_one()
            if row.status not in starts:
                raise MandateTransitionInvalid(mandate_id, row.status, to)
            row.status = to
            row.updated_at = now
            if action == "approve":
                row.approved_at = now
            if event_type:
                session.add(AgentEvent(id=uuid4().hex, mandate_id=mandate_id, type=event_type, payload={}))
            if action == "cancel":
                session.execute(update(BidProposal).where(BidProposal.mandate_id == mandate_id,
                                                          BidProposal.status == "pending")
                                .values(status="expired", decided_at=now))
            session.commit()
            return _q_mandate(session, mandate_id)

    def set_mandate_status(self, mandate_id: str, status: str, *, expected: tuple[str, ...] | None = None) -> bool:
        """Compare-and-set: only moves a mandate whose status is one of `expected`."""
        with self._session_factory() as session:
            stmt = update(Mandate).where(Mandate.id == mandate_id).values(status=status, updated_at=func.now())
            if expected is not None:
                stmt = stmt.where(Mandate.status.in_(expected))
            changed = session.execute(stmt).rowcount or 0
            session.commit()
            return changed > 0

    # --- events -----------------------------------------------------------

    def add_event(self, mandate_id: str, type: str, payload: dict | None = None) -> EventRecord:
        with self._session_factory() as session:
            row = AgentEvent(id=uuid4().hex, mandate_id=mandate_id, type=type, payload=payload or {})
            session.add(row)
            session.commit()
            session.refresh(row)
            return _event(row)

    def get_event(self, event_id: str) -> EventRecord | None:
        with self._session_factory() as session:
            row = session.get(AgentEvent, event_id)
            return None if row is None else _event(row)

    def mark_event_processed(self, event_id: str) -> None:
        with self._session_factory() as session:
            session.execute(update(AgentEvent).where(AgentEvent.id == event_id, AgentEvent.processed_at.is_(None))
                            .values(processed_at=func.now()))
            session.commit()

    def events(self, mandate_id: str) -> list[EventRecord]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(AgentEvent).where(AgentEvent.mandate_id == mandate_id).order_by(AgentEvent.created_at)
            ).all()
            return [_event(row) for row in rows]

    # --- worker: event leases (plan decision 3) ------------------------------

    def claim_events(self, now: datetime, lease_seconds: float, *, max_mandates: int = 4,
                     max_attempts: int = 3) -> list[list[EventRecord]]:
        """Lease every unprocessed event of up to `max_mandates` mandates, oldest
        first, in one short transaction. A mandate with an event already leased
        is skipped, so one mandate never runs in two workers. Returns one list of
        events per mandate, oldest first. Events past `max_attempts` are set aside
        (processed) so a poisoned event cannot loop."""
        cutoff = now - timedelta(seconds=lease_seconds)
        with self._session_factory() as session:
            session.execute(update(AgentEvent).where(AgentEvent.processed_at.is_(None),
                                                     AgentEvent.attempts >= max_attempts,
                                                     or_(AgentEvent.claimed_at.is_(None), AgentEvent.claimed_at < cutoff))
                            .values(processed_at=now))
            leased = select(AgentEvent.mandate_id).where(AgentEvent.processed_at.is_(None),
                                                         AgentEvent.claimed_at >= cutoff)
            rows = session.scalars(
                select(AgentEvent)
                .where(AgentEvent.processed_at.is_(None),
                       or_(AgentEvent.claimed_at.is_(None), AgentEvent.claimed_at < cutoff),
                       AgentEvent.mandate_id.not_in(leased))
                .order_by(AgentEvent.created_at, AgentEvent.id).limit(200)
                .with_for_update(skip_locked=True)
            ).all()
            groups: dict[str, list[AgentEvent]] = {}
            for row in rows:
                if row.mandate_id in groups or len(groups) < max_mandates:
                    groups.setdefault(row.mandate_id, []).append(row)
            for group in groups.values():
                for row in group:
                    row.claimed_at = now
                    row.attempts = (row.attempts or 0) + 1
            session.commit()
            return [[_event(row) for row in group] for group in groups.values()]

    def finish_events(self, event_ids: list[str], now: datetime) -> None:
        with self._session_factory() as session:
            session.execute(update(AgentEvent).where(AgentEvent.id.in_(event_ids), AgentEvent.processed_at.is_(None))
                            .values(processed_at=now))
            session.commit()

    def release_events(self, event_ids: list[str]) -> None:
        """Give the lease back without counting the attempt: the mandate was busy."""
        with self._session_factory() as session:
            session.execute(update(AgentEvent).where(AgentEvent.id.in_(event_ids))
                            .values(claimed_at=None, attempts=AgentEvent.attempts - 1))
            session.commit()

    def retry_events(self, event_ids: list[str], retry_at: datetime, lease_seconds: float) -> None:
        """Keep the lease, and the attempt, until `retry_at`: the run failed and is
        tried again then. claim_events takes an event whose lease is older than
        `lease_seconds`, so the lease is back-dated to end exactly at `retry_at`."""
        with self._session_factory() as session:
            session.execute(update(AgentEvent).where(AgentEvent.id.in_(event_ids), AgentEvent.processed_at.is_(None))
                            .values(claimed_at=retry_at - timedelta(seconds=lease_seconds)))
            session.commit()

    def park_events(self, event_ids: list[str], retry_at: datetime, lease_seconds: float) -> None:
        """An outage outlasted the attempts: the events wait until `retry_at` with
        their attempts reset, and `payload.parked` counts how often (worker.MAX_PARKS)."""
        with self._session_factory() as session:
            rows = session.scalars(select(AgentEvent).where(AgentEvent.id.in_(event_ids),
                                                            AgentEvent.processed_at.is_(None))).all()
            for row in rows:
                row.attempts = 0
                row.claimed_at = retry_at - timedelta(seconds=lease_seconds)
                row.payload = {**(row.payload or {}), "parked": int((row.payload or {}).get("parked", 0)) + 1}
            session.commit()

    def expire_mandates(self, now: datetime) -> list[str]:
        """Active or paused mandates past their deadline end: `completed` when the
        target is won, else `expired`. Returns the expired ones."""
        expired = []
        with self._session_factory() as session:
            ids = session.scalars(
                select(Mandate.id).where(Mandate.status.in_(("active", "paused")), Mandate.deadline <= now)
                .order_by(Mandate.id).with_for_update(skip_locked=True)
            ).all()
            for mandate_id in ids:
                status = "completed" if _q_fulfilled(session, _q_mandate(session, mandate_id), now) else "expired"
                session.execute(update(Mandate).where(Mandate.id == mandate_id).values(status=status, updated_at=now))
                if status == "expired":
                    expired.append(mandate_id)
            session.commit()
        return expired

    # --- runs -------------------------------------------------------------

    def count_counted_runs(self, mandate_id: str) -> int:
        """Runs that count toward max_turns: every run the gate let through, except
        runs that failed because the model provider did (outage, timeout, 5xx)."""
        with self._session_factory() as session:
            return _q_counted_runs(session, mandate_id)

    def record_run(self, mandate_id: str, event_id: str | None, status: str, gate_result: dict) -> RunRecord:
        with self._session_factory() as session:
            row = AgentRun(id=uuid4().hex, mandate_id=mandate_id, event_id=event_id, status=status,
                           gate_result=gate_result,
                           finished_at=func.now() if status != "running" else None)
            session.add(row)
            session.commit()
            session.refresh(row)
            return _run(row)

    def try_start_run(self, mandate_id: str, event_id: str | None, gate_result: dict) -> RunRecord | None:
        """A `running` run, or None when the mandate already has one (unique partial index)."""
        try:
            return self.record_run(mandate_id, event_id, "running", gate_result)
        except IntegrityError as exc:
            if "uq_agent_runs_one_running" not in str(exc.orig):
                raise
            return None

    def reap_stale_runs(self, mandate_id: str, started_before: datetime) -> int:
        """Fail `running` runs older than the run timeout, so a crashed worker
        cannot hold a mandate's run slot forever."""
        with self._session_factory() as session:
            reaped = session.scalars(
                update(AgentRun)
                .where(AgentRun.mandate_id == mandate_id, AgentRun.status == "running",
                       AgentRun.started_at < started_before)
                .values(status="failed", finished_at=func.now(), error="run timed out")
                .returning(AgentRun.id)
            ).all()
            session.commit()
        for run_id in reaped:
            logger.warning("agent run %s: still running after the time limit, marked as failed", run_id)
        return len(reaped)

    def finish_run(self, run_id: str, status: str, **fields) -> None:
        with self._session_factory() as session:
            session.execute(update(AgentRun).where(AgentRun.id == run_id)
                            .values(status=status, finished_at=func.now(), **fields))
            session.commit()

    def runs(self, mandate_id: str) -> list[RunRecord]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(AgentRun).where(AgentRun.mandate_id == mandate_id).order_by(AgentRun.started_at)
            ).all()
            return [_run(row) for row in rows]

    # --- steps ------------------------------------------------------------

    def record_step(self, run_id: str, step_index: int, kind: str, status: str, *, tool_name=None, args=None,
                    result=None, rejection_code=None, latency_ms=None) -> StepRecord:
        with self._session_factory() as session:
            row = AgentStep(id=uuid4().hex, run_id=run_id, step_index=step_index, kind=kind, status=status,
                            tool_name=tool_name, args=args, result=result, rejection_code=rejection_code,
                            latency_ms=latency_ms)
            session.add(row)
            session.commit()
            session.refresh(row)
            return _step(row)

    def steps(self, run_ids: list[str]) -> dict[str, list[StepRecord]]:
        """Steps of each run, in order, keyed by run id."""
        found: dict[str, list[StepRecord]] = {run_id: [] for run_id in run_ids}
        if not run_ids:
            return found
        with self._session_factory() as session:
            rows = session.scalars(
                select(AgentStep).where(AgentStep.run_id.in_(run_ids)).order_by(AgentStep.run_id, AgentStep.step_index)
            ).all()
            for row in rows:
                found[row.run_id].append(_step(row))
        return found

    # --- accounting -------------------------------------------------------

    def touched_lots(self, mandate_id: str, buyer_id: str) -> list[TouchedLot]:
        with self._session_factory() as session:
            return _q_touched(session, mandate_id, buyer_id)

    def create_proposal(self, proposal: ProposalRecord) -> ProposalRecord:
        """Insert a pending proposal. DuplicateProposal when one is already pending for the lot;
        MandateNotActive when the buyer paused or cancelled the mandate since the run began.
        The mandate is locked first, so a cancel either finishes before (and this refuses)
        or starts after (and expires what this inserted)."""
        with self._session_factory() as session:
            mandate = _q_mandate(session, proposal.mandate_id, lock=True)
            if mandate is None or mandate.status != "active":
                raise MandateNotActive(proposal.mandate_id, "missing" if mandate is None else mandate.status)
            row = BidProposal(
                id=proposal.id, mandate_id=proposal.mandate_id, run_id=proposal.run_id, kind=proposal.kind,
                lot_id=proposal.lot_id, substitute_species_id=proposal.substitute_species_id,
                buyer_id=proposal.buyer_id, price_per_kg=proposal.price_per_kg, quantity_kg=proposal.quantity_kg,
                total=proposal.total, reason=proposal.reason, evidence=proposal.evidence, status=proposal.status,
                expires_at=proposal.expires_at,
            )
            session.add(row)
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                if "uq_bid_proposals_pending_lot" in str(exc.orig):
                    raise DuplicateProposal(proposal.lot_id) from exc
                raise
            session.refresh(row)
            return _proposal(row)

    def proposals(self, mandate_id: str) -> list[ProposalRecord]:
        with self._session_factory() as session:
            return _q_proposals(session, mandate_id)

    # --- web push subscriptions -------------------------------------------

    def save_push_subscription(self, buyer_id: str, endpoint: str, keys: dict) -> None:
        """Upsert by endpoint: a browser re-subscribing, or a device changing hands, keeps one row.
        A re-save counts as new, and only the buyer's newest MAX_SUBSCRIPTIONS_PER_BUYER stay."""
        from sqlalchemy.dialects.postgresql import insert

        from apps.main_api.agent.push import MAX_SUBSCRIPTIONS_PER_BUYER

        with self._session_factory() as session:
            session.execute(
                insert(PushSubscription).values(id=uuid4().hex, buyer_id=buyer_id, endpoint=endpoint, keys=keys)
                .on_conflict_do_update(index_elements=[PushSubscription.endpoint],
                                       set_={"buyer_id": buyer_id, "keys": keys, "created_at": func.now()})
            )
            keep = (select(PushSubscription.id).where(PushSubscription.buyer_id == buyer_id)
                    .order_by(PushSubscription.created_at.desc(), PushSubscription.id.desc())
                    .limit(MAX_SUBSCRIPTIONS_PER_BUYER))
            session.execute(delete(PushSubscription).where(PushSubscription.buyer_id == buyer_id,
                                                           PushSubscription.id.not_in(keep)))
            session.commit()

    def delete_push_subscription(self, buyer_id: str, endpoint: str) -> bool:
        with self._session_factory() as session:
            deleted = session.execute(
                delete(PushSubscription).where(PushSubscription.buyer_id == buyer_id,
                                               PushSubscription.endpoint == endpoint)
            ).rowcount
            session.commit()
            return bool(deleted)

    def push_subscriptions(self, buyer_id: str) -> list[Subscription]:
        with self._session_factory() as session:
            rows = session.scalars(select(PushSubscription).where(PushSubscription.buyer_id == buyer_id)).all()
            return [Subscription(row.buyer_id, row.endpoint, dict(row.keys)) for row in rows]

    # --- Gate 2: approval -------------------------------------------------

    def approve_proposal(self, proposal_id: str, buyer_id: str,
                         now: datetime | Callable[[], datetime]) -> Decision:
        """Claim, recheck and place in ONE transaction (spec section 8).

        Locks in the one order every writer uses, mandate -> proposal -> lot, so
        an approval never deadlocks with another approval, a reject or a cancel.
        A concurrent approval of the same proposal waits on the mandate lock,
        then finds it no longer pending: ProposalNotPending (409). So does one
        that waited on a cancel, which expired it.

        `now` may be a clock; it is read once every lock is held, so time spent
        waiting on a lock cannot let a bid in after the auction ended."""
        from apps.main_api.db.lot_repository import _place_bid_in

        with self._session_factory() as session:
            mandate, row = self._lock_and_claim(session, proposal_id, buyer_id)
            if row.kind == "substitute":
                now = _read(now)
                failure = recheck_substitute(mandate, _proposal(row), now)
                if failure is None:
                    if session.get(MandateSubstitute, (row.mandate_id, row.substitute_species_id)) is None:
                        session.add(MandateSubstitute(mandate_id=row.mandate_id,
                                                      species_id=row.substitute_species_id, approved_at=now))
                    # The species widens what the agent may buy: wake it to look.
                    session.add(AgentEvent(id=uuid4().hex, mandate_id=row.mandate_id, type="substitute_approved",
                                           payload={"proposal_id": row.id,
                                                    "substitute_species_id": row.substitute_species_id}))
                    return self._decide(session, row, "placed", now)
                return self._fail(session, row, failure, now)

            session.execute(select(Lot.id).where(Lot.id == row.lot_id).with_for_update())
            now = _read(now)
            lot = _q_lot_view(session, row.lot_id)
            status = mandate_status(mandate, _q_touched(session, mandate.id, mandate.buyer_id),
                                    _q_proposals(session, mandate.id), _q_counted_runs(session, mandate.id), now)
            failure = recheck_bid(mandate, lot, _proposal(row), status, now)
            if failure is not None:
                return self._fail(session, row, failure, now)
            try:
                bid = _place_bid_in(session, row.lot_id, buyer_id, Decimal(row.price_per_kg), now=now)
            except LotClosed:
                return self._fail(session, row, ("LOT_CLOSED", "Lelang lot ini sudah selesai."), now)
            except BidOutbid as exc:
                return self._fail(session, row, ("OUTBID", f"Keduluan bid lain {rupiah(exc.current_highest_per_kg)}/kg."), now)
            row.placed_bid_id = bid.id
            return self._decide(session, row, "placed", now)

    def reject_proposal(self, proposal_id: str, buyer_id: str, now: datetime) -> Decision:
        with self._session_factory() as session:
            _, row = self._lock_and_claim(session, proposal_id, buyer_id)
            session.add(AgentEvent(id=uuid4().hex, mandate_id=row.mandate_id, type="proposal_rejected",
                                   payload={"proposal_id": row.id, "kind": row.kind, "lot_id": row.lot_id,
                                            "substitute_species_id": row.substitute_species_id}))
            return self._decide(session, row, "rejected_by_user", now, outcome="rejected")

    def buyer_proposals(self, buyer_id: str, *, status: str | None = None,
                        mandate_id: str | None = None) -> list[ProposalRecord]:
        stmt = select(BidProposal).where(BidProposal.buyer_id == buyer_id)
        if status is not None:
            stmt = stmt.where(BidProposal.status == status)
        if mandate_id is not None:
            stmt = stmt.where(BidProposal.mandate_id == mandate_id)
        with self._session_factory() as session:
            rows = session.scalars(stmt.order_by(BidProposal.expires_at, BidProposal.created_at)).all()
            return [_proposal(row) for row in rows]

    def proposals_for_lot(self, lot_id: str) -> list[ProposalRecord]:
        with self._session_factory() as session:
            rows = session.scalars(select(BidProposal).where(BidProposal.lot_id == lot_id)).all()
            return [_proposal(row) for row in rows]

    def get_proposal(self, proposal_id: str) -> ProposalRecord | None:
        with self._session_factory() as session:
            row = session.get(BidProposal, proposal_id)
            return None if row is None else _proposal(row)

    def expire_proposals(self, now: datetime) -> int:
        """Pending proposals past their expiry become `expired` (spec: undecided until auction_ends_at).

        Their kilos and budget are free again, so each active mandate that lost
        one gets a `proposal_expired` event in the same transaction, one per
        mandate however many expired. A paused or ended mandate gets none."""
        with self._session_factory() as session:
            expired = session.execute(
                update(BidProposal).where(BidProposal.status == "pending", BidProposal.expires_at <= now)
                .values(status="expired", decided_at=now)
                .returning(BidProposal.id, BidProposal.mandate_id, BidProposal.lot_id)
            ).all()
            by_mandate: dict[str, list] = defaultdict(list)
            for proposal_id, mandate_id, lot_id in expired:
                by_mandate[mandate_id].append((proposal_id, lot_id))
            active = set(session.scalars(select(Mandate.id).where(
                Mandate.id.in_(list(by_mandate)), Mandate.status == "active"))) if by_mandate else set()
            for mandate_id in sorted(active):
                rows = sorted(by_mandate[mandate_id], key=lambda r: (r[1] or "", r[0]))
                session.add(AgentEvent(id=uuid4().hex, mandate_id=mandate_id, type="proposal_expired", payload={
                    "proposal_ids": [r[0] for r in rows], "lot_ids": sorted({r[1] for r in rows if r[1]})}))
            session.commit()
            return len(expired)

    @classmethod
    def _lock_and_claim(cls, session: Session, proposal_id: str, buyer_id: str) -> tuple[MandateRecord, BidProposal]:
        """Lock the proposal's mandate, then claim the proposal. The mandate id is
        read without a lock first; a proposal never changes mandate, so it holds."""
        mandate_id = session.scalar(
            select(BidProposal.mandate_id).where(BidProposal.id == proposal_id, BidProposal.buyer_id == buyer_id)
        )
        if mandate_id is None:
            raise ProposalNotFound(proposal_id)
        mandate = _q_mandate(session, mandate_id, lock=True)
        return mandate, cls._claim(session, proposal_id, buyer_id)

    @staticmethod
    def _claim(session: Session, proposal_id: str, buyer_id: str) -> BidProposal:
        row = session.execute(
            select(BidProposal).where(BidProposal.id == proposal_id, BidProposal.buyer_id == buyer_id)
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ProposalNotFound(proposal_id)
        if row.status != "pending":
            raise ProposalNotPending(proposal_id, row.status)
        return row

    @staticmethod
    def _decide(session: Session, row: BidProposal, status: str, now: datetime, outcome: str | None = None,
                failure: tuple[str, str] | None = None) -> Decision:
        row.status = status
        row.decided_at = now
        if failure is not None:
            row.failure_code = failure[0]
            # The readable reason is kept with the proposal: the number in it
            # (who outbid, by how much) is only true at this moment.
            row.evidence = {**(row.evidence or {}), "recheck": {"code": failure[0], "message": failure[1]}}
        session.commit()
        session.refresh(row)
        return Decision(_proposal(row), outcome or status, *(failure or (None, None)))

    def _fail(self, session: Session, row: BidProposal, failure: tuple[str, str], now: datetime) -> Decision:
        session.add(AgentEvent(id=uuid4().hex, mandate_id=row.mandate_id, type="recheck_failed",
                               payload={"proposal_id": row.id, "lot_id": row.lot_id, "failure_code": failure[0]}))
        return self._decide(session, row, "failed_recheck", now, failure=failure)

    # --- lot reads for tools ----------------------------------------------

    def search_lots(
        self,
        species_ids: tuple[str, ...],
        *,
        ends_after: datetime,
        ends_before: datetime | None = None,
        limit: int = 20,
    ) -> list[LotView]:
        """Active lots of these species whose auction ends after `ends_after`, soonest first."""
        leader = _leader_lateral()
        stmt = (
            select(Lot, LandingPoint.name, leader.c.leader_buyer_id, leader.c.highest_per_kg)
            .join(LandingPoint, LandingPoint.id == Lot.landing_point_id)
            .outerjoin(leader, true())
            .where(Lot.status == "active", Lot.species_id.in_(species_ids), Lot.auction_ends_at > ends_after)
            .order_by(Lot.auction_ends_at, Lot.id)
            .limit(limit)
        )
        if ends_before is not None:
            stmt = stmt.where(Lot.auction_ends_at <= ends_before)
        with self._session_factory() as session:
            return [_lot_view(*row) for row in session.execute(stmt).all()]

    def get_lot(self, lot_id: str) -> LotView | None:
        with self._session_factory() as session:
            return _q_lot_view(session, lot_id)

    def bids(self, lot_id: str) -> list[BidView]:
        with self._session_factory() as session:
            rows = session.scalars(select(Bid).where(Bid.lot_id == lot_id).order_by(Bid.created_at, Bid.id)).all()
            return [BidView(id=row.id, buyer_id=row.buyer_id, amount_per_kg=Decimal(row.amount_per_kg),
                            created_at=row.created_at) for row in rows]

    def winning_prices(self, species_id: str, since: datetime, until: datetime) -> list[Decimal]:
        """Winning price per kg of each allocated lot of the species that ended in the window."""
        with self._session_factory() as session:
            rows = session.execute(
                select(func.max(Bid.amount_per_kg))
                .join(Lot, Lot.id == Bid.lot_id)
                .where(Lot.species_id == species_id, Lot.status == "allocated",
                       Lot.auction_ends_at >= since, Lot.auction_ends_at <= until)
                .group_by(Lot.id)
            ).scalars().all()
            return [Decimal(value) for value in rows]

    def latest_card(self, species_id: str) -> dict | None:
        with self._session_factory() as session:
            return session.scalar(
                select(Lot.knowledge_snapshot)
                .where(Lot.species_id == species_id, Lot.knowledge_snapshot.is_not(None))
                .order_by(Lot.created_at.desc(), Lot.id)
                .limit(1)
            )

    def reviews(self, species_id: str) -> list[ReviewView]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(CommercialBuyerReview).where(CommercialBuyerReview.species_id == species_id)
                .order_by(CommercialBuyerReview.created_at.desc())
            ).all()
            return [ReviewView(processing_suitability=row.processing_suitability, actual_use=row.actual_use,
                               comment=row.comment, substitute_acceptance=row.substitute_acceptance,
                               created_at=row.created_at) for row in rows]

    def list_species(self) -> list[SpeciesView]:
        with self._session_factory() as session:
            rows = session.scalars(select(FishSpecies).order_by(FishSpecies.id)).all()
            return [SpeciesView(id=row.id, normalized_label=row.normalized_label,
                                common_name_id=row.common_name_id) for row in rows]


def _mandate(row: Mandate, subs: tuple[str, ...]) -> MandateRecord:
    return MandateRecord(
        id=row.id, buyer_id=row.buyer_id, species_id=row.species_id, target_kg=Decimal(row.target_kg),
        max_price_per_kg=Decimal(row.max_price_per_kg), budget_total=Decimal(row.budget_total),
        deadline=row.deadline, status=row.status, allow_substitutes=row.allow_substitutes,
        max_turns=row.max_turns, instruction_text=row.instruction_text, approved_at=row.approved_at,
        created_at=row.created_at, substitute_species_ids=subs,
    )


def _event(row: AgentEvent) -> EventRecord:
    return EventRecord(id=row.id, mandate_id=row.mandate_id, type=row.type, payload=row.payload or {},
                       created_at=row.created_at, processed_at=row.processed_at,
                       claimed_at=row.claimed_at, attempts=row.attempts or 0)


def _run(row: AgentRun) -> RunRecord:
    return RunRecord(id=row.id, mandate_id=row.mandate_id, event_id=row.event_id, status=row.status,
                     gate_result=row.gate_result, terminal_action=row.terminal_action,
                     message_to_user=row.message_to_user, started_at=row.started_at, finished_at=row.finished_at,
                     model=row.model, input_tokens=row.input_tokens, output_tokens=row.output_tokens,
                     cost_usd=None if row.cost_usd is None else Decimal(row.cost_usd), latency_ms=row.latency_ms,
                     error=row.error, failure_kind=row.failure_kind)


def _step(row: AgentStep) -> StepRecord:
    return StepRecord(id=row.id, run_id=row.run_id, step_index=row.step_index, kind=row.kind, status=row.status,
                      tool_name=row.tool_name, args=row.args, result=row.result, rejection_code=row.rejection_code,
                      latency_ms=row.latency_ms, created_at=row.created_at)


def _proposal(row: BidProposal) -> ProposalRecord:
    def dec(value):
        return None if value is None else Decimal(value)

    return ProposalRecord(
        id=row.id, mandate_id=row.mandate_id, buyer_id=row.buyer_id, kind=row.kind, status=row.status,
        lot_id=row.lot_id, substitute_species_id=row.substitute_species_id, price_per_kg=dec(row.price_per_kg),
        quantity_kg=dec(row.quantity_kg), total=dec(row.total), reason=row.reason, evidence=row.evidence,
        run_id=row.run_id, failure_code=row.failure_code, placed_bid_id=row.placed_bid_id,
        expires_at=row.expires_at, created_at=row.created_at, decided_at=row.decided_at,
    )


def _lot_view(lot: Lot, landing_point_name, leader_buyer_id, highest) -> LotView:
    return LotView(
        id=lot.id, species_id=lot.species_id, quantity_kg=Decimal(lot.quantity_kg),
        size_category=lot.size_category, starting_price_per_kg=Decimal(lot.starting_price_per_kg),
        status=lot.status, auction_starts_at=lot.auction_starts_at, auction_ends_at=lot.auction_ends_at,
        landing_point_id=lot.landing_point_id, landing_point_name=landing_point_name,
        highest_per_kg=None if highest is None else Decimal(highest), leader_buyer_id=leader_buyer_id,
        allocated_buyer_id=lot.allocated_buyer_id, seller_fisher_group=lot.seller_fisher_group,
        knowledge_snapshot=lot.knowledge_snapshot, landed_at=lot.landed_at,
    )


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
