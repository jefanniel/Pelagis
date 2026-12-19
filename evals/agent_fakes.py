"""In-memory twin of SqlAgentRepository for unit tests (no database).

Same method names and return types. The rules that matter to the agent are
reproduced, not approximated: the leader is the highest bid, earliest on a
tie; a mandate has at most one `running` run; mandate status changes are
compare-and-set. Test helpers (add_lot, add_bid, add_proposal, ...) set state up.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import count
from uuid import uuid4

from apps.main_api.agent.accounting import mandate_status
from apps.main_api.agent.approval import (
    Decision,
    ProposalNotFound,
    ProposalNotPending,
    recheck_bid,
    recheck_substitute,
)
from apps.main_api.agent.records import (
    BidView,
    TRANSITIONS,
    DuplicateProposal,
    MandateNotActive,
    EventRecord,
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

T0 = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)


class InMemoryAgentRepository:
    def __init__(self, species: list[SpeciesView] | None = None, start: datetime = T0):
        # Default timestamps tick up from `start`; set it to the test's "now".
        self._start = start
        self.mandates: dict[str, MandateRecord] = {}
        self.events_: dict[str, EventRecord] = {}
        self.runs_: dict[str, RunRecord] = {}
        self.steps_: list[StepRecord] = []
        self.proposals_: dict[str, ProposalRecord] = {}
        self.push_: dict = {}
        self.lots: dict[str, LotView] = {}
        self.landing_points: dict[str, str] = {}
        self.bids_: list[tuple[str, BidView]] = []  # (lot_id, bid)
        self.reviews_: dict[str, list[ReviewView]] = {}
        self.species = species or []
        self._clock = count()

    def _tick(self) -> datetime:
        # Strictly increasing timestamps so "earliest on a tie" is well defined.
        return self._start + timedelta(microseconds=next(self._clock))

    # --- test helpers -----------------------------------------------------

    def add_lot(self, lot: LotView) -> LotView:
        self.lots[lot.id] = lot
        return lot

    def add_bid(self, lot_id: str, buyer_id: str, amount: str | Decimal, at: datetime | None = None) -> BidView:
        bid = BidView(id=uuid4().hex, buyer_id=buyer_id, amount_per_kg=Decimal(amount), created_at=at or self._tick())
        self.bids_.append((lot_id, bid))
        return bid

    def add_proposal(self, proposal: ProposalRecord) -> ProposalRecord:
        self.proposals_[proposal.id] = proposal
        return proposal

    def add_review(self, species_id: str, review: ReviewView) -> None:
        self.reviews_.setdefault(species_id, []).append(review)

    def _lot_bids(self, lot_id: str) -> list[BidView]:
        return [bid for bid_lot, bid in self.bids_ if bid_lot == lot_id]

    def _leader(self, lot_id: str) -> BidView | None:
        bids = self._lot_bids(lot_id)
        return min(bids, key=lambda b: (-b.amount_per_kg, b.created_at)) if bids else None

    def _view(self, lot: LotView) -> LotView:
        leader = self._leader(lot.id)
        return replace(
            lot,
            landing_point_name=lot.landing_point_name or self.landing_points.get(lot.landing_point_id),
            highest_per_kg=leader.amount_per_kg if leader else None,
            leader_buyer_id=leader.buyer_id if leader else None,
        )

    # --- mandates ---------------------------------------------------------

    def create_mandate(self, mandate: MandateRecord) -> MandateRecord:
        self.mandates[mandate.id] = mandate
        return mandate

    def get_mandate(self, mandate_id: str) -> MandateRecord | None:
        return self.mandates.get(mandate_id)

    def list_mandates(self, buyer_id: str) -> list[MandateRecord]:
        return [m for m in reversed(list(self.mandates.values())) if m.buyer_id == buyer_id]

    def transition_mandate(self, mandate_id: str, action: str, now: datetime) -> MandateRecord:
        starts, to, event_type = TRANSITIONS[action]
        mandate = self.mandates[mandate_id]
        if mandate.status not in starts:
            raise MandateTransitionInvalid(mandate_id, mandate.status, to)
        self.mandates[mandate_id] = replace(mandate, status=to,
                                            approved_at=now if action == "approve" else mandate.approved_at)
        if event_type:
            self.add_event(mandate_id, event_type, {})
        if action == "cancel":
            for p in [p for p in self.proposals_.values() if p.mandate_id == mandate_id and p.status == "pending"]:
                self._set(p, now, status="expired")
        return self.mandates[mandate_id]

    def set_mandate_status(self, mandate_id: str, status: str, *, expected: tuple[str, ...] | None = None) -> bool:
        mandate = self.mandates.get(mandate_id)
        if mandate is None or (expected is not None and mandate.status not in expected):
            return False
        self.mandates[mandate_id] = replace(mandate, status=status)
        return True

    # --- events -----------------------------------------------------------

    def add_event(self, mandate_id: str, type: str, payload: dict | None = None,
                  created_at: datetime | None = None) -> EventRecord:
        event = EventRecord(id=uuid4().hex, mandate_id=mandate_id, type=type, payload=payload or {},
                            created_at=created_at or self._tick())
        self.events_[event.id] = event
        return event

    def get_event(self, event_id: str) -> EventRecord | None:
        return self.events_.get(event_id)

    def mark_event_processed(self, event_id: str) -> None:
        event = self.events_[event_id]
        if event.processed_at is None:
            self.events_[event_id] = replace(event, processed_at=self._tick())

    def events(self, mandate_id: str) -> list[EventRecord]:
        return sorted((e for e in self.events_.values() if e.mandate_id == mandate_id), key=lambda e: e.created_at)

    # --- worker leases (same rules as SqlAgentRepository.claim_events) -------

    def claim_events(self, now, lease_seconds, *, max_mandates=4, max_attempts=3):
        cutoff = now - timedelta(seconds=lease_seconds)

        def free(e):
            return e.processed_at is None and (e.claimed_at is None or e.claimed_at < cutoff)

        for e in list(self.events_.values()):
            if free(e) and e.attempts >= max_attempts:
                self.events_[e.id] = replace(e, processed_at=now)
        leased = {e.mandate_id for e in self.events_.values() if e.processed_at is None
                  and e.claimed_at is not None and e.claimed_at >= cutoff}
        groups: dict[str, list] = {}
        for e in sorted(self.events_.values(), key=lambda e: (e.created_at, e.id)):
            if free(e) and e.mandate_id not in leased and (e.mandate_id in groups or len(groups) < max_mandates):
                claimed = replace(e, claimed_at=now, attempts=e.attempts + 1)
                self.events_[e.id] = claimed
                groups.setdefault(e.mandate_id, []).append(claimed)
        return list(groups.values())

    def finish_events(self, event_ids, now):
        for event_id in event_ids:
            if self.events_[event_id].processed_at is None:
                self.events_[event_id] = replace(self.events_[event_id], processed_at=now)

    def release_events(self, event_ids):
        for event_id in event_ids:
            e = self.events_[event_id]
            self.events_[event_id] = replace(e, claimed_at=None, attempts=e.attempts - 1)

    def retry_events(self, event_ids, retry_at, lease_seconds):
        for event_id in event_ids:
            e = self.events_[event_id]
            if e.processed_at is None:
                self.events_[event_id] = replace(e, claimed_at=retry_at - timedelta(seconds=lease_seconds))

    def expire_mandates(self, now):
        ids = [m.id for m in self.mandates.values() if m.status in ("active", "paused") and m.deadline <= now]
        expired = []
        for mandate_id in ids:
            m = self.mandates[mandate_id]
            won = mandate_status(m, self.touched_lots(m.id, m.buyer_id), self.proposals(m.id),
                                 self.count_counted_runs(m.id), now).kg_won >= m.target_kg
            self.mandates[mandate_id] = replace(m, status="completed" if won else "expired")
            if not won:
                expired.append(mandate_id)
        return expired

    # --- runs -------------------------------------------------------------

    def count_counted_runs(self, mandate_id: str) -> int:
        return sum(1 for r in self.runs_.values() if r.mandate_id == mandate_id and r.status != "skipped_by_gate"
                   and r.failure_kind != "provider")

    def record_run(self, mandate_id: str, event_id: str | None, status: str, gate_result: dict,
                   started_at: datetime | None = None) -> RunRecord:
        run = RunRecord(id=uuid4().hex, mandate_id=mandate_id, event_id=event_id, status=status,
                        gate_result=gate_result, started_at=started_at or self._tick())
        self.runs_[run.id] = run
        return run

    def try_start_run(self, mandate_id: str, event_id: str | None, gate_result: dict) -> RunRecord | None:
        if any(r.mandate_id == mandate_id and r.status == "running" for r in self.runs_.values()):
            return None
        return self.record_run(mandate_id, event_id, "running", gate_result)

    def reap_stale_runs(self, mandate_id: str, started_before: datetime) -> int:
        reaped = 0
        for run in self.runs_.values():
            if run.mandate_id == mandate_id and run.status == "running" and run.started_at < started_before:
                run.status = "failed"
                run.extra["error"] = "run timed out"
                reaped += 1
        return reaped

    def finish_run(self, run_id: str, status: str, **fields) -> None:
        run = self.runs_[run_id]
        run.status = status
        run.finished_at = self._tick()
        for name, value in fields.items():
            # The columns RunRecord carries; anything else (prompt_version) goes to extra.
            if hasattr(run, name) and name != "extra":
                setattr(run, name, value)
            else:
                run.extra[name] = value

    def runs(self, mandate_id: str) -> list[RunRecord]:
        return sorted((r for r in self.runs_.values() if r.mandate_id == mandate_id), key=lambda r: r.started_at)

    # --- steps ------------------------------------------------------------

    def record_step(self, run_id: str, step_index: int, kind: str, status: str, *, tool_name=None, args=None,
                    result=None, rejection_code=None, latency_ms=None) -> StepRecord:
        if run_id not in self.runs_:
            raise KeyError(f"no run {run_id}")  # the foreign key, as Postgres would refuse
        if any(s.run_id == run_id and s.step_index == step_index for s in self.steps_):
            raise ValueError(f"step {step_index} of run {run_id} exists")  # uq_agent_steps_run_index
        step = StepRecord(id=uuid4().hex, run_id=run_id, step_index=step_index, kind=kind, status=status,
                          tool_name=tool_name, args=args, result=result, rejection_code=rejection_code,
                          latency_ms=latency_ms, created_at=self._tick())
        self.steps_.append(step)
        return step

    def steps(self, run_ids: list[str]) -> dict[str, list[StepRecord]]:
        return {run_id: sorted((s for s in self.steps_ if s.run_id == run_id), key=lambda s: s.step_index)
                for run_id in run_ids}

    # --- accounting -------------------------------------------------------

    def touched_lots(self, mandate_id: str, buyer_id: str) -> list[TouchedLot]:
        placed = {p.lot_id for p in self.proposals_.values() if p.mandate_id == mandate_id and p.status == "placed"}
        touched = []
        for lot_id in sorted(placed):
            if self._holder(lot_id, buyer_id) != mandate_id:
                continue  # a later bid by another of the buyer's mandates holds it
            lot = self.lots[lot_id]
            leader = self._leader(lot_id)
            own = [b.amount_per_kg for b in self._lot_bids(lot_id) if b.buyer_id == buyer_id]
            touched.append(TouchedLot(
                lot_id=lot_id, quantity_kg=lot.quantity_kg, status=lot.status, auction_ends_at=lot.auction_ends_at,
                allocated_buyer_id=lot.allocated_buyer_id, leader_buyer_id=leader.buyer_id if leader else None,
                buyer_max_bid=max(own) if own else None,
            ))
        return touched

    def _holder(self, lot_id: str, buyer_id: str) -> str | None:
        """The mandate whose placed bid is the buyer's latest agent bid on the lot (as _q_touched)."""
        bids = {bid.id: bid for bid_lot, bid in self.bids_ if bid_lot == lot_id}
        placed = [p for p in self.proposals_.values()
                  if p.lot_id == lot_id and p.buyer_id == buyer_id and p.status == "placed"]
        with_bid = [p for p in placed if p.placed_bid_id in bids]
        if with_bid:
            best = max(with_bid, key=lambda p: (bids[p.placed_bid_id].amount_per_kg, bids[p.placed_bid_id].created_at))
            return best.mandate_id
        # Hand-built proposals without a bid id: the latest one holds the lot.
        return max(placed, key=lambda p: p.created_at or T0).mandate_id if placed else None

    def create_proposal(self, proposal: ProposalRecord) -> ProposalRecord:
        mandate = self.mandates.get(proposal.mandate_id)
        if mandate is None or mandate.status != "active":
            raise MandateNotActive(proposal.mandate_id, "missing" if mandate is None else mandate.status)
        if proposal.lot_id is not None and any(
            p.mandate_id == proposal.mandate_id and p.lot_id == proposal.lot_id and p.status == "pending"
            for p in self.proposals_.values()
        ):
            raise DuplicateProposal(proposal.lot_id)  # uq_bid_proposals_pending_lot
        proposal = replace(proposal, created_at=proposal.created_at or self._tick())
        self.proposals_[proposal.id] = proposal
        return proposal

    def proposals(self, mandate_id: str) -> list[ProposalRecord]:
        return [p for p in self.proposals_.values() if p.mandate_id == mandate_id]

    # --- bids (the rules of SqlLotRepository.place_bid, outbid events included) ---

    def place_bid(self, lot_id: str, buyer_id: str, amount: str | Decimal, now: datetime | None = None) -> BidView:
        from apps.main_api.errors import BidOutbid, LotClosed

        amount = Decimal(amount)
        lot = self.lots[lot_id]
        if lot.status != "active" or (now or self._start) >= lot.auction_ends_at:
            raise LotClosed(lot_id)
        leader = self._leader(lot_id)
        if leader is not None and amount <= leader.amount_per_kg:
            raise BidOutbid(leader.amount_per_kg)
        if leader is None and amount < lot.starting_price_per_kg:
            raise BidOutbid(lot.starting_price_per_kg, "bid must be at least the starting price")
        bid = self.add_bid(lot_id, buyer_id, amount)
        if leader is not None and leader.buyer_id != buyer_id:
            for mandate in self.mandates.values():
                placed_here = any(p.mandate_id == mandate.id and p.lot_id == lot_id and p.status == "placed"
                                  for p in self.proposals_.values())
                if mandate.buyer_id == leader.buyer_id and mandate.status == "active" and placed_here:
                    self.add_event(mandate.id, "outbid", {"lot_id": lot_id,
                                                          "previous_amount_per_kg": str(leader.amount_per_kg),
                                                          "new_amount_per_kg": str(amount)})
        return bid

    # --- web push subscriptions ---------------------------------------------

    def save_push_subscription(self, buyer_id, endpoint, keys):
        from apps.main_api.agent.push import MAX_SUBSCRIPTIONS_PER_BUYER, Subscription
        self.push_.pop(endpoint, None)  # a re-save counts as the newest
        self.push_[endpoint] = Subscription(buyer_id, endpoint, dict(keys))
        mine = [e for e, s in self.push_.items() if s.buyer_id == buyer_id]
        for old in mine[:-MAX_SUBSCRIPTIONS_PER_BUYER]:
            del self.push_[old]

    def delete_push_subscription(self, buyer_id, endpoint):
        sub = self.push_.get(endpoint)
        if sub is None or sub.buyer_id != buyer_id:
            return False
        del self.push_[endpoint]
        return True

    def push_subscriptions(self, buyer_id):
        return [s for s in self.push_.values() if s.buyer_id == buyer_id]

    # --- Gate 2 -------------------------------------------------------------

    def _claim(self, proposal_id: str, buyer_id: str) -> ProposalRecord:
        proposal = self.proposals_.get(proposal_id)
        if proposal is None or proposal.buyer_id != buyer_id:
            raise ProposalNotFound(proposal_id)
        if proposal.status != "pending":
            raise ProposalNotPending(proposal_id, proposal.status)
        return proposal

    def _set(self, proposal: ProposalRecord, now: datetime, **fields) -> ProposalRecord:
        updated = replace(proposal, decided_at=now, **fields)
        self.proposals_[proposal.id] = updated
        return updated

    def _fail(self, proposal, failure, now) -> Decision:
        self.add_event(proposal.mandate_id, "recheck_failed",
                       {"proposal_id": proposal.id, "lot_id": proposal.lot_id, "failure_code": failure[0]})
        evidence = {**(proposal.evidence or {}), "recheck": {"code": failure[0], "message": failure[1]}}
        updated = self._set(proposal, now, status="failed_recheck", failure_code=failure[0], evidence=evidence)
        return Decision(updated, "failed_recheck", *failure)

    def approve_proposal(self, proposal_id: str, buyer_id: str, now) -> Decision:
        from apps.main_api.errors import BidOutbid, LotClosed

        proposal = self._claim(proposal_id, buyer_id)
        now = now() if callable(now) else now  # a clock is read after the claim, as the SQL store does
        mandate = self.mandates[proposal.mandate_id]
        if proposal.kind == "substitute":
            failure = recheck_substitute(mandate, proposal, now)
            if failure:
                return self._fail(proposal, failure, now)
            if proposal.substitute_species_id not in mandate.substitute_species_ids:
                self.mandates[mandate.id] = replace(
                    mandate, substitute_species_ids=(*mandate.substitute_species_ids, proposal.substitute_species_id))
            self.add_event(mandate.id, "substitute_approved",
                           {"proposal_id": proposal.id, "substitute_species_id": proposal.substitute_species_id})
            return Decision(self._set(proposal, now, status="placed"), "placed")
        status = mandate_status(mandate, self.touched_lots(mandate.id, mandate.buyer_id), self.proposals(mandate.id),
                                self.count_counted_runs(mandate.id), now)
        failure = recheck_bid(mandate, self.get_lot(proposal.lot_id), proposal, status, now)
        if failure:
            return self._fail(proposal, failure, now)
        try:
            bid = self.place_bid(proposal.lot_id, buyer_id, proposal.price_per_kg, now)
        except (LotClosed, BidOutbid) as exc:
            return self._fail(proposal, ("LOT_CLOSED", "Lelang lot ini sudah selesai.") if isinstance(exc, LotClosed)
                              else ("OUTBID", "Keduluan bid lain."), now)
        return Decision(self._set(proposal, now, status="placed", placed_bid_id=bid.id), "placed")

    def reject_proposal(self, proposal_id: str, buyer_id: str, now: datetime) -> Decision:
        proposal = self._claim(proposal_id, buyer_id)
        self.add_event(proposal.mandate_id, "proposal_rejected",
                       {"proposal_id": proposal.id, "kind": proposal.kind, "lot_id": proposal.lot_id,
                        "substitute_species_id": proposal.substitute_species_id})
        return Decision(self._set(proposal, now, status="rejected_by_user"), "rejected")

    def buyer_proposals(self, buyer_id: str, *, status: str | None = None, mandate_id: str | None = None):
        found = [p for p in self.proposals_.values() if p.buyer_id == buyer_id
                 and (status is None or p.status == status) and (mandate_id is None or p.mandate_id == mandate_id)]
        return sorted(found, key=lambda p: (p.expires_at or T0, p.created_at or T0))

    def proposals_for_lot(self, lot_id: str) -> list[ProposalRecord]:
        return [p for p in self.proposals_.values() if p.lot_id == lot_id]

    def get_proposal(self, proposal_id: str) -> ProposalRecord | None:
        return self.proposals_.get(proposal_id)

    def expire_proposals(self, now: datetime) -> int:
        stale = [p for p in self.proposals_.values() if p.status == "pending" and p.expires_at and p.expires_at <= now]
        by_mandate: dict[str, list] = {}
        for proposal in stale:
            self._set(proposal, now, status="expired")
            by_mandate.setdefault(proposal.mandate_id, []).append(proposal)
        for mandate_id, lost in sorted(by_mandate.items()):
            if self.mandates[mandate_id].status == "active":
                lost.sort(key=lambda p: (p.lot_id or "", p.id))
                self.add_event(mandate_id, "proposal_expired", {
                    "proposal_ids": [p.id for p in lost], "lot_ids": sorted({p.lot_id for p in lost if p.lot_id})})
        return len(stale)

    # --- lot reads --------------------------------------------------------

    def search_lots(self, species_ids, *, ends_after, ends_before=None, limit=20) -> list[LotView]:
        found = [
            lot for lot in self.lots.values()
            if lot.status == "active" and lot.species_id in species_ids and lot.auction_ends_at > ends_after
            and (ends_before is None or lot.auction_ends_at <= ends_before)
        ]
        found.sort(key=lambda lot: (lot.auction_ends_at, lot.id))
        return [self._view(lot) for lot in found[:limit]]

    def get_lot(self, lot_id: str) -> LotView | None:
        lot = self.lots.get(lot_id)
        return None if lot is None else self._view(lot)

    def bids(self, lot_id: str) -> list[BidView]:
        return sorted(self._lot_bids(lot_id), key=lambda b: (b.created_at, b.id))

    def winning_prices(self, species_id: str, since: datetime, until: datetime) -> list[Decimal]:
        prices = []
        for lot in self.lots.values():
            if lot.species_id == species_id and lot.status == "allocated" and since <= lot.auction_ends_at <= until:
                leader = self._leader(lot.id)
                if leader:
                    prices.append(leader.amount_per_kg)
        return prices

    def latest_card(self, species_id: str) -> dict | None:
        cards = [lot for lot in self.lots.values() if lot.species_id == species_id and lot.knowledge_snapshot]
        cards.sort(key=lambda lot: lot.auction_starts_at, reverse=True)
        return cards[0].knowledge_snapshot if cards else None

    def reviews(self, species_id: str) -> list[ReviewView]:
        return list(self.reviews_.get(species_id, []))

    def list_species(self) -> list[SpeciesView]:
        return list(self.species)
