"""The agent's read tools (spec section 7). The proposal and terminal tools are
in agent/write_tools.py.

Every tool returns the same envelope, {"ok": true, "data": ...} or
{"ok": false, "error": {"code", "message"}}; errors go back to the model as
results, never as exceptions. Arguments are validated by the pydantic models
below, which are also the schemas the model is given. Numbers (prices, kg,
budget, statistics) are computed here from repository rows.

Free text written by other people (lot `seller_fisher_group`, review
`comment` and `actual_use`) is screened and wrapped as untrusted data. A
screen hit is recorded on the context; the runner logs it as a `screener`
step and revokes the propose tools for the rest of the run.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.main_api.agent.accounting import mandate_status, money, price_stats
from apps.main_api.agent.records import LotView, MandateRecord
from apps.main_api.agent.screener import WITHHELD, ScreenResult, screen, untrusted
from apps.main_api.services.reference_cards import REFERENCE, fill_from_reference

# A lot must have more than this left to be proposable (spec section 7), so
# search hides lots that are already too close to their end.
MIN_MINUTES_LEFT = 3
_CARD_FIELDS = ("common_name", "scientific_name", "taste", "texture", "processing_methods",
                "commercial_uses", "similar_or_substitute_species", "potential_buyer_segments")


@dataclass
class ToolContext:
    """One run's view of the world. `now` is fixed for the run."""

    repo: object
    mandate: MandateRecord
    now: datetime
    run_id: str | None = None
    write_revoked: bool = False
    screener_hits: list[dict] = field(default_factory=list)
    # Filled by the write tools: proposals made in this run, and the terminal
    # action once finish_turn succeeds ({action, message_to_user, question}).
    proposals: list = field(default_factory=list)
    terminal: dict | None = None
    # finish_turn pushes back once per run when kg remain and eligible lots exist.
    coverage_pushed: bool = False
    # Model calls the run has left after the current one (set by the runner).
    steps_left: int = 99

    @property
    def buyer_id(self) -> str:
        return self.mandate.buyer_id

    def flag(self, source: str, result: ScreenResult, *, revoke: bool = True) -> None:
        """Record a screen hit for the trace and, by default, revoke the propose tools.

        The excerpt goes to the run's `screener` step (Jejak Agen) and never
        into the tool result the model reads. `revoke=False` is for text left
        out of the result entirely (a flagged review): the model sees no trace
        of it, so there is nothing to have been steered by."""
        self.screener_hits.append({"source": source, "rules": list(result.rules), "excerpt": result.excerpt,
                                   "revoked": revoke})
        if revoke:
            self.write_revoked = True


def ok(data) -> dict:
    return {"ok": True, "data": data}


def err(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


def _minutes_left(lot: LotView, now: datetime) -> int:
    return max(0, math.floor((lot.auction_ends_at - now).total_seconds() / 60))


def _status(lot: LotView, now: datetime) -> str:
    # An active lot past its end is closed, whether or not a reader has written that yet.
    return "closed" if lot.status == "active" and now >= lot.auction_ends_at else lot.status


def _price(value: Decimal | None) -> str | None:
    return None if value is None else str(money(value))


def _screened(ctx: ToolContext, source: str, text: str | None):
    """Untrusted wrapper for clean text; withheld (and the run's writes revoked) for flagged text."""
    if not text:
        return None
    result = screen(text)
    if result.suspicious:
        ctx.flag(source, result)
        return {**WITHHELD, "rules": list(result.rules)}
    return untrusted(text)


def _screened_value(ctx: ToolContext, source: str, value):
    """A card value: each string screened (a list item by item), anything else as is."""
    if isinstance(value, str):
        return _screened(ctx, source, value)
    if isinstance(value, list):
        return [_screened_value(ctx, f"{source}[{i}]", item) for i, item in enumerate(value)]
    return value


# --- argument models (also the schemas the model sees) ---------------------

class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GetMandateStatusArgs(_Args):
    """Where the mandate stands: kg won, leading and pending, money committed, budget and turns left."""


class SearchLotsArgs(_Args):
    """Active auction lots the mandate may bid on, soonest-ending first."""

    species_id: str | None = Field(default=None, description="One of the mandate's species; default is all of them")
    ends_before: datetime | None = Field(default=None, description="Only lots whose auction ends by this time")
    limit: int = Field(default=10, ge=1, le=20)


class LotArgs(_Args):
    lot_id: str = Field(min_length=1, max_length=120)


class PriceStatsArgs(_Args):
    """Winning prices per kg on Pelagis for a species over the last `days` days."""

    species_id: str = Field(min_length=1, max_length=80)
    days: int = Field(default=30, ge=7, le=90)


class SpeciesArgs(_Args):
    species_id: str = Field(min_length=1, max_length=80)


# --- read tools ---------------------------------------------------------------

def get_mandate_status(ctx: ToolContext, args: GetMandateStatusArgs) -> dict:
    repo, mandate = ctx.repo, ctx.mandate
    status = mandate_status(mandate, repo.touched_lots(mandate.id, mandate.buyer_id), repo.proposals(mandate.id),
                            repo.count_counted_runs(mandate.id), ctx.now)
    return ok({**status.as_dict(), "target_kg": str(mandate.target_kg),
               "max_price_per_kg": str(mandate.max_price_per_kg), "budget_total": str(mandate.budget_total),
               "species_ids": list(mandate.species_set), "allow_substitutes": mandate.allow_substitutes})


def search_lots(ctx: ToolContext, args: SearchLotsArgs) -> dict:
    allowed = ctx.mandate.species_set
    if args.species_id is not None and args.species_id not in allowed:
        return err("SPECIES_NOT_IN_MANDATE", f"{args.species_id} is not one of the mandate's species {list(allowed)}")
    species = (args.species_id,) if args.species_id else allowed
    lots = ctx.repo.search_lots(species, ends_after=ctx.now + timedelta(minutes=MIN_MINUTES_LEFT),
                                ends_before=args.ends_before, limit=args.limit)
    return ok([
        {
            "lot_id": lot.id,
            "species_id": lot.species_id,
            "quantity_kg": str(lot.quantity_kg),
            "size_category": lot.size_category,
            "starting_price_per_kg": _price(lot.starting_price_per_kg),
            "highest_per_kg": _price(lot.highest_per_kg),
            "i_am_leading": lot.leader_buyer_id == ctx.buyer_id,
            "minutes_left": _minutes_left(lot, ctx.now),
            "landing_point": lot.landing_point_name,
        }
        for lot in lots
    ])


def get_lot(ctx: ToolContext, args: LotArgs) -> dict:
    lot = ctx.repo.get_lot(args.lot_id)
    if lot is None:
        return err("LOT_NOT_FOUND", f"no lot {args.lot_id}")
    card = lot.knowledge_snapshot or {}
    return ok({
        "lot_id": lot.id,
        "species_id": lot.species_id,
        "in_mandate": lot.species_id in ctx.mandate.species_set,
        "status": _status(lot, ctx.now),
        "quantity_kg": str(lot.quantity_kg),
        "size_category": lot.size_category,
        "starting_price_per_kg": _price(lot.starting_price_per_kg),
        "highest_per_kg": _price(lot.highest_per_kg),
        "i_am_leading": lot.leader_buyer_id == ctx.buyer_id,
        "minutes_left": _minutes_left(lot, ctx.now),
        "auction_ends_at": lot.auction_ends_at.isoformat(),
        "published_at": lot.auction_starts_at.isoformat(),
        # Null when the operator did not enter one: freshness is then unknown.
        "landed_at": lot.landed_at.isoformat() if lot.landed_at else None,
        "landing_point": lot.landing_point_name,
        "seller_fisher_group": _screened(ctx, f"lot:{lot.id}:seller_fisher_group", lot.seller_fisher_group),
        "card_summary": {key: _screened_value(ctx, f"lot:{lot.id}:card.{key}", card.get(key))
                         for key in ("taste", "texture", "processing_methods", "commercial_uses") if card.get(key)},
    })


def get_bid_history(ctx: ToolContext, args: LotArgs) -> dict:
    if ctx.repo.get_lot(args.lot_id) is None:
        return err("LOT_NOT_FOUND", f"no lot {args.lot_id}")
    bids = ctx.repo.bids(args.lot_id)
    labels: dict[str, str] = {}
    for bid in bids:  # oldest first: "Bidder 1" is whoever bid first, as bidder_labels() numbers them
        if bid.buyer_id != ctx.buyer_id and bid.buyer_id not in labels:
            labels[bid.buyer_id] = f"Bidder {len(labels) + 1}"
    return ok([
        {"bidder": "You" if bid.buyer_id == ctx.buyer_id else labels[bid.buyer_id],
         "amount_per_kg": _price(bid.amount_per_kg), "at": bid.created_at.isoformat()}
        for bid in bids
    ])


def get_price_stats(ctx: ToolContext, args: PriceStatsArgs) -> dict:
    prices = ctx.repo.winning_prices(args.species_id, ctx.now - timedelta(days=args.days), ctx.now)
    return ok({"species_id": args.species_id, "days": args.days,
               "source": "winning prices of allocated Pelagis lots", **price_stats(prices)})


def _resolve_substitutes(names: list[str], species) -> list[str]:
    """Species ids for card substitute names. Cards keep the taxonomy name first,
    e.g. "Kembung (Indian mackerel)" (services/reference_cards.py)."""
    by_name = {}
    for sp in species:
        by_name[sp.normalized_label.casefold()] = sp.id
        by_name[sp.normalized_label.replace("_", " ").casefold()] = sp.id
        by_name[sp.common_name_id.casefold()] = sp.id
    resolved = []
    for name in names:
        head = re.split(r"\s*\(", name, maxsplit=1)[0].strip().casefold()
        species_id = by_name.get(head)
        if species_id and species_id not in resolved:
            resolved.append(species_id)
    return resolved


def get_knowledge_card(ctx: ToolContext, args: SpeciesArgs) -> dict:
    species = ctx.repo.list_species()
    if args.species_id not in {sp.id for sp in species}:
        return err("SPECIES_NOT_FOUND", f"no species {args.species_id}")
    snapshot = ctx.repo.latest_card(args.species_id)
    if snapshot:
        card, source = fill_from_reference(snapshot, args.species_id), "lot_snapshot"
        # Verified only when the card cites sources and the field was not filled
        # from the uncited notes (fill_from_reference names such fields in
        # limitations). Seeded fixture cards cite nothing.
        notes = " ".join(card.get("limitations") or [])
        filled_from_notes = "reference notes" in notes and "similar species" in notes
        substitutes_verified = bool(snapshot.get("sources")) and not filled_from_notes
    elif args.species_id.removeprefix("species_") in REFERENCE:
        card = fill_from_reference({"limitations": []}, args.species_id)
        source, substitutes_verified = "reference_notes", False
    else:
        return err("NO_CARD", f"no card for {args.species_id}")
    substitutes = list(card.get("similar_or_substitute_species") or [])
    return ok({
        "species_id": args.species_id,
        "source": source,
        **{key: _screened_value(ctx, f"card:{args.species_id}:{key}", card.get(key))
           for key in _CARD_FIELDS if card.get(key) is not None},
        # Resolved from the raw names: a flagged name is withheld above but its
        # id, if it maps to a real species, is still a fact the code checked.
        "substitute_species_ids": _resolve_substitutes(substitutes, species),
        "substitutes_verified": substitutes_verified,
        "limitations": _screened_value(ctx, f"card:{args.species_id}:limitations", card.get("limitations") or []),
    })


REVIEWS_SHOWN = 10


def get_species_reviews(ctx: ToolContext, args: SpeciesArgs) -> dict:
    """The newest clean reviews and the average over every clean one.

    A review with flagged text is left out whole, score included: it was
    written to steer the agent, so none of it is evidence. Leaving it out,
    rather than withholding the field and revoking the run's writes, means one
    planted review cannot stop every run that reads the species' reviews."""
    clean, withheld = [], 0
    for i, r in enumerate(ctx.repo.reviews(args.species_id)):  # newest first
        hits = [(f"review:{i}:{name}", screen(text)) for name, text in
                (("actual_use", r.actual_use), ("comment", r.comment)) if text]
        flagged = [(source, result) for source, result in hits if result.suspicious]
        for source, result in flagged:
            ctx.flag(source, result, revoke=False)
        if flagged:
            withheld += 1
        else:
            clean.append(r)
    scores = [r.processing_suitability for r in clean]
    average = None if not scores else str((Decimal(sum(scores)) / len(scores)).quantize(Decimal("0.01")))
    return ok({
        "species_id": args.species_id,
        "n": len(clean),
        "withheld": withheld,
        "avg_processing_suitability": average,
        "reviews": [
            {"processing_suitability": r.processing_suitability,
             "actual_use": untrusted(r.actual_use) if r.actual_use else None,
             "comment": untrusted(r.comment) if r.comment else None}
            for r in clean[:REVIEWS_SHOWN]
        ],
    })


@dataclass(frozen=True)
class Tool:
    name: str
    args: type[_Args]
    fn: Callable[[ToolContext, _Args], dict]
    description: str
    kind: str  # read | proposal | terminal


READ_TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool("get_mandate_status", GetMandateStatusArgs, get_mandate_status,
             "Where the mandate stands: kg won, leading and pending, committed money, budget and turns left.", "read"),
        Tool("search_lots", SearchLotsArgs, search_lots,
             "Active lots of the mandate's species that end more than 3 minutes from now.", "read"),
        Tool("get_lot", LotArgs, get_lot, "Details of one lot.", "read"),
        Tool("get_bid_history", LotArgs, get_bid_history, "Bids on a lot, oldest first; your own are 'You'.", "read"),
        Tool("get_price_stats", PriceStatsArgs, get_price_stats,
             "Median, p25 and p75 winning price per kg on Pelagis; insufficient_data under 3 lots.", "read"),
        Tool("get_knowledge_card", SpeciesArgs, get_knowledge_card,
             "The species card, including substitutes resolved to species ids.", "read"),
        Tool("get_species_reviews", SpeciesArgs, get_species_reviews,
             "Average processing suitability from buyer reviews, and screened comments.", "read"),
    )
}


def call_tool(ctx: ToolContext, tools: dict[str, Tool], name: str, raw_args: dict | None) -> dict:
    """Validate arguments and run one tool. Never raises for bad input."""
    tool = tools.get(name)
    if tool is None:
        return err("UNKNOWN_TOOL", f"no tool named {name}")
    try:
        args = tool.args.model_validate(raw_args or {})
    except ValidationError as exc:
        return err("INVALID_ARGS", "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()))
    return tool.fn(ctx, args)
