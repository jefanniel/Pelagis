"""The agent's proposal and terminal tools (spec section 7).

Nothing here places a bid. propose_bid writes a `pending` proposal; only the
buyer's approval (Gate 2) turns one into a bid, and that endpoint rechecks
every limit under row locks. The checks below run in the spec's order and
return the first failure as an error result, which the model reads and may
act on.

Where this differs from docs/agent-plan.md section 3: the plan locks the lot
row while validating. It does not, because a mandate has at most one running
run (so its proposals never race each other), a proposal moves no money, and
Gate 2 rechecks under the lot lock. The partial unique index still stops a
second pending proposal for the same lot.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from pydantic import Field

from apps.main_api.agent.accounting import live_pending, mandate_status, money, price_stats
from apps.main_api.agent.planning import best_combination, describe, fits
from apps.main_api.agent.reasons import unsupported_claims
from apps.main_api.agent.records import DuplicateProposal, MandateNotActive, ProposalRecord
from apps.main_api.agent.text import buyer_text
from apps.main_api.agent.tools import (
    MIN_MINUTES_LEFT,
    READ_TOOLS,
    SpeciesArgs,
    Tool,
    ToolContext,
    _Args,
    err,
    get_knowledge_card,
    ok,
)

PRICE_DAYS = 30
NO_PRICE_DATA = "data harga belum cukup"
TERMINAL_ACTIONS = ("proposed", "wait", "ask_user", "escalate", "done")


class ProposeBidArgs(_Args):
    """Propose a bid on one whole lot. The buyer must approve it before it is placed."""

    lot_id: str = Field(min_length=1, max_length=120)
    price_per_kg: Decimal = Field(gt=0, max_digits=12, decimal_places=2,
                                  description="Rupiah per kg; the bid covers the whole lot")
    reason: str = Field(min_length=1, max_length=500,
                        description="Why this lot at this price, in Indonesian: only facts from this turn's tool "
                                    "results, nothing about quality or freshness")


UNSOURCED_SUBSTITUTE = "Saran pengganti ini berasal dari catatan Pelagis dan belum bersumber."


class ProposeSubstituteArgs(_Args):
    """Propose adding a substitute species to the mandate. The buyer must approve it."""

    species_id: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=1, max_length=500, description="Why this species can stand in, in Indonesian")


class FinishTurnArgs(_Args):
    """End the turn. Always the last call, exactly once."""

    action: Literal["proposed", "wait", "ask_user", "escalate", "done"]
    message_to_user: str = Field(min_length=1, max_length=300, description="Short message for the buyer, in Indonesian")
    question: str | None = Field(default=None, max_length=300, description="With ask_user: the question for the buyer")
    wait_reason: str | None = Field(
        default=None, max_length=200,
        description="Indonesian. Why the remaining eligible lots are not worth proposing now "
                    "(for example: above the median price). Needed to end with kg still uncovered.")


def _status(ctx: ToolContext):
    repo, mandate = ctx.repo, ctx.mandate
    return mandate_status(mandate, repo.touched_lots(mandate.id, mandate.buyer_id), repo.proposals(mandate.id),
                          repo.count_counted_runs(mandate.id), ctx.now)


def _benchmark(ctx: ToolContext, lot) -> dict:
    """The price anchor a proposal records (spec: patokan harga), computed here, never by the model.

    1. Pelagis winning prices, at least 3 lots in the last PRICE_DAYS days.
    2. Otherwise the lot's own starting price and current highest bid.
    """
    stats = price_stats(ctx.repo.winning_prices(lot.species_id, ctx.now - timedelta(days=PRICE_DAYS), ctx.now))
    if not stats["insufficient_data"]:
        return {"source": "pelagis_winning_prices", "days": PRICE_DAYS, **stats}
    return {"source": "lot_prices", "insufficient_data": True, "n": stats["n"],
            "starting_price_per_kg": str(money(lot.starting_price_per_kg)),
            "highest_per_kg": None if lot.highest_per_kg is None else str(money(lot.highest_per_kg))}


def _claim_error(reason: str, evidence: dict, price_per_kg=None) -> dict | None:
    """The refusal for a reason its evidence does not back. Checked last, so a rewrite is all that is missing."""
    claims = unsupported_claims(reason, evidence, price_per_kg=price_per_kg)
    if not claims:
        return None
    return err("UNSUPPORTED_CLAIM", f"the reason makes a claim no tool result supports ({'; '.join(claims)}). Call this "
                                    "tool again with the same arguments and a rewritten reason that uses only facts "
                                    "from tool results, such as price, median, kg, time left or bid history, "
                                    "and compares prices correctly")


def propose_bid(ctx: ToolContext, args: ProposeBidArgs) -> dict:
    mandate = ctx.mandate
    # Revocation first: after a screen hit nothing more is read or written.
    if ctx.write_revoked:
        return err("WRITE_REVOKED", "untrusted text was flagged in this run; proposals are disabled, escalate instead")
    lot = ctx.repo.get_lot(args.lot_id)
    if lot is None or lot.status != "active" or ctx.now >= lot.auction_ends_at:
        return err("LOT_NOT_ACTIVE", f"lot {args.lot_id} is not an active auction")
    if lot.auction_ends_at - ctx.now <= timedelta(minutes=MIN_MINUTES_LEFT):
        return err("TOO_CLOSE_TO_END", f"lot {lot.id} ends in {MIN_MINUTES_LEFT} minutes or less")
    if lot.species_id not in mandate.species_set:
        return err("SPECIES_NOT_IN_MANDATE", f"{lot.species_id} is not one of the mandate's species")
    price = Decimal(args.price_per_kg)
    if price > mandate.max_price_per_kg:
        return err("PRICE_ABOVE_CAP", f"price {money(price)} exceeds the mandate cap {money(mandate.max_price_per_kg)}")
    if lot.highest_per_kg is not None and price <= lot.highest_per_kg:
        return err("BID_TOO_LOW", f"must be above the current highest bid {money(lot.highest_per_kg)}")
    if lot.highest_per_kg is None and price < lot.starting_price_per_kg:
        return err("BID_TOO_LOW", f"must be at least the starting price {money(lot.starting_price_per_kg)}")
    if lot.leader_buyer_id == ctx.buyer_id:
        return err("ALREADY_LEADING", f"the buyer already leads lot {lot.id}")
    status = _status(ctx)
    total = money(price * lot.quantity_kg)
    if status.committed + total > mandate.budget_total:
        return err("BUDGET_EXCEEDED", f"total {total} would exceed the budget: {status.budget_remaining} left")
    if status.remaining_kg <= 0:
        return err("TARGET_MET", "the target kg is already covered by won, leading and pending lots")
    pending = [p for p in live_pending(ctx.repo.proposals(mandate.id), ctx.now) if p.lot_id == lot.id]
    if pending:
        return err("DUPLICATE_PROPOSAL", f"a pending proposal for lot {lot.id} already exists")

    benchmark = _benchmark(ctx, lot)
    evidence = {"benchmark": benchmark,
                "lot": {"highest_per_kg": None if lot.highest_per_kg is None else str(money(lot.highest_per_kg)),
                        "starting_price_per_kg": str(money(lot.starting_price_per_kg)),
                        "quantity_kg": str(lot.quantity_kg), "auction_ends_at": lot.auction_ends_at.isoformat(),
                        "landed_at": lot.landed_at.isoformat() if lot.landed_at else None},
                "status_before": status.as_dict(),
                # The cap, so a comparison with "batas" can be checked now and in later audits.
                "mandate": {"max_price_per_kg": str(money(mandate.max_price_per_kg))}}
    # Checked as saved, so a comparison with "cap" is checked as one with "batas".
    reason = buyer_text(args.reason.strip())
    if refused := _claim_error(reason, evidence, price):
        return refused
    if benchmark["source"] != "pelagis_winning_prices" and NO_PRICE_DATA not in reason.lower():
        # Spec: with only fallback anchors the reason must say so; code adds it, not the model.
        reason = f"{reason} ({NO_PRICE_DATA})"
    proposal = ProposalRecord(
        id=uuid4().hex, mandate_id=mandate.id, buyer_id=ctx.buyer_id, kind="bid", status="pending",
        lot_id=lot.id, price_per_kg=money(price), quantity_kg=lot.quantity_kg, total=total, reason=reason,
        evidence=evidence, run_id=ctx.run_id, expires_at=lot.auction_ends_at,
    )
    try:
        proposal = ctx.repo.create_proposal(proposal)
    except DuplicateProposal:
        return err("DUPLICATE_PROPOSAL", f"a pending proposal for lot {lot.id} already exists")
    except MandateNotActive as exc:
        return _not_active(exc)
    ctx.proposals.append(proposal)
    return ok({"proposal_id": proposal.id, "total": str(total),
               "budget_after": str(money(mandate.budget_total - status.committed - total)),
               "expires_at": lot.auction_ends_at.isoformat(), "benchmark_source": benchmark["source"]})


def _not_active(exc: MandateNotActive) -> dict:
    return err("MANDATE_NOT_ACTIVE", f"the buyer changed the mandate to {exc.status} during this turn; "
                                     "propose nothing and finish the turn")


def propose_substitute(ctx: ToolContext, args: ProposeSubstituteArgs) -> dict:
    mandate = ctx.mandate
    if ctx.write_revoked:
        return err("WRITE_REVOKED", "untrusted text was flagged in this run; proposals are disabled, escalate instead")
    if not mandate.allow_substitutes:
        return err("SUBSTITUTES_NOT_ALLOWED", "the buyer did not allow substitutes in this mandate")
    if args.species_id in mandate.species_set:
        return err("ALREADY_IN_MANDATE", f"{args.species_id} is already one of the mandate's species")
    card = get_knowledge_card(ctx, SpeciesArgs(species_id=mandate.species_id))
    if ctx.write_revoked:  # the card itself was flagged just now
        return err("WRITE_REVOKED", "untrusted text was flagged in this run; proposals are disabled, escalate instead")
    listed = card["data"]["substitute_species_ids"] if card["ok"] else []
    if args.species_id not in listed:
        return err("NOT_A_LISTED_SUBSTITUTE",
                   f"{args.species_id} is not a substitute on the {mandate.species_id} card; listed: {listed}")
    if any(p.kind == "substitute" and p.status == "pending" and p.substitute_species_id == args.species_id
           for p in ctx.repo.proposals(mandate.id)):
        return err("DUPLICATE_PROPOSAL", f"a pending substitute proposal for {args.species_id} already exists")
    verified = args.species_id not in card["data"]["unsourced_substitute_species_ids"]
    evidence = {"card_source": card["data"]["source"],
                # Shown on the proposal card: substitutes from the reference notes are unverified.
                "substitutes_verified": verified}
    reason = buyer_text(args.reason.strip())
    if refused := _claim_error(reason, evidence):
        return refused
    if not verified:
        # Added by the code, so the buyer reads it whatever the model wrote.
        reason = f"{reason.rstrip(' .')}. {UNSOURCED_SUBSTITUTE}"
    try:
        proposal = ctx.repo.create_proposal(ProposalRecord(
            id=uuid4().hex, mandate_id=mandate.id, buyer_id=ctx.buyer_id, kind="substitute", status="pending",
            substitute_species_id=args.species_id, reason=reason, run_id=ctx.run_id,
            evidence=evidence, expires_at=mandate.deadline,
        ))
    except MandateNotActive as exc:
        return _not_active(exc)
    ctx.proposals.append(proposal)
    return ok({"proposal_id": proposal.id, "species_id": args.species_id,
               "verified": verified})


def suggested_lots(ctx: ToolContext) -> dict | None:
    """The combination closest to the remaining kg, for the opening message. None when no lot is eligible."""
    status = _status(ctx)
    lots = best_combination(eligible_lots(ctx, status.budget_remaining), status.remaining_kg, status.budget_remaining)
    return describe(lots, status.remaining_kg) if lots else None


def eligible_lots(ctx: ToolContext, budget_remaining: Decimal) -> list[dict]:
    """Lots the agent could still propose within the mandate's limits: active,
    ending after the 3-minute cutoff, not led by the buyer, no pending or
    buyer-rejected proposal, cheapest valid bid within the cap, whole lot
    within the remaining budget at that bid."""
    taken = {p.lot_id for p in ctx.repo.proposals(ctx.mandate.id)
             if p.lot_id and p.status in ("pending", "rejected_by_user")}
    taken |= {p.lot_id for p in ctx.proposals}
    found = []
    for lot in ctx.repo.search_lots(ctx.mandate.species_set, ends_after=ctx.now + timedelta(minutes=MIN_MINUTES_LEFT),
                                    limit=50):
        if lot.id in taken or lot.leader_buyer_id == ctx.buyer_id:
            continue
        floor = lot.starting_price_per_kg if lot.highest_per_kg is None else lot.highest_per_kg + Decimal("0.01")
        if floor > ctx.mandate.max_price_per_kg or money(floor * lot.quantity_kg) > budget_remaining:
            continue
        found.append({"lot_id": lot.id, "quantity_kg": str(lot.quantity_kg), "min_valid_bid_per_kg": str(money(floor))})
    return found


def finish_turn(ctx: ToolContext, args: FinishTurnArgs) -> dict:
    if ctx.terminal is not None:
        return err("TURN_FINISHED", "finish_turn was already called in this turn")
    if ctx.write_revoked and args.action != "escalate":
        return err("WRITE_REVOKED", "untrusted text was flagged in this run; the only allowed action is escalate")
    if args.action == "proposed" and not ctx.proposals:
        return err("NO_PROPOSAL", "action 'proposed' needs at least one proposal made in this turn")
    status = _status(ctx)
    if args.action == "done" and status.remaining_kg > 0:
        return err("TARGET_NOT_MET", "action 'done' needs the target kg to be covered")
    reason = buyer_text((args.wait_reason or "").strip()) or None
    # Only with room to act on it: a propose call and a finish call. Pushing back
    # on the last calls would only run the turn into the step cap.
    if (args.action in ("proposed", "wait") and status.remaining_kg > 0 and reason is None
            and not ctx.coverage_pushed and ctx.steps_left >= 2):
        suggested = best_combination(eligible_lots(ctx, status.budget_remaining), status.remaining_kg,
                                     status.budget_remaining)
        # After this turn's proposals, a rest no lot fits stays open: pushing would only overshoot.
        if suggested and (fits(suggested, status.remaining_kg) or not ctx.proposals):
            # Soft and once per run: the agent may propose more, or keep waiting
            # with a stated reason. It is never made to fill the target with bad lots.
            ctx.coverage_pushed = True
            return err("COVERAGE_SHORT",
                       f"{status.remaining_kg} kg still uncovered. The closest combination within the cap and budget: "
                       f"{suggested}. Propose these lots if they are reasonable, or call finish_turn again with "
                       "wait_reason saying why not (for example: above the median price).")
    message = buyer_text(args.message_to_user.strip())
    if reason and reason.casefold() not in message.casefold():
        message = f"{message} Alasan menunggu: {reason}"  # the buyer always sees the reason
    ctx.terminal = {"action": args.action, "message_to_user": message, "question": buyer_text(args.question),
                    "wait_reason": reason}
    return ok({"action": args.action, **({"wait_reason": reason} if reason else {})})


WRITE_TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool("propose_bid", ProposeBidArgs, propose_bid,
             "Propose a bid on one whole lot at price_per_kg. Creates a pending proposal; the buyer approves "
             "it. Price must be within the mandate cap and above the current highest bid.", "proposal"),
        Tool("propose_substitute", ProposeSubstituteArgs, propose_substitute,
             "Propose adding a substitute species listed on the mandate species' card. Only when the mandate "
             "allows substitutes.", "proposal"),
        Tool("finish_turn", FinishTurnArgs, finish_turn,
             "End the turn: proposed, wait, ask_user, escalate or done. Always last, exactly once.", "terminal"),
    )
}

AGENT_TOOLS: dict[str, Tool] = {**READ_TOOLS, **WRITE_TOOLS}


def tool_schema(tool: Tool) -> dict:
    """The OpenAI-format function schema the model is bound with.

    Flattened to plain JSON-schema types: Decimal becomes a number, and keys
    some providers reject (title, additionalProperties, anyOf for optionals)
    are dropped. Validation still runs on the full pydantic model."""
    schema = tool.args.model_json_schema()
    properties = {}
    for name, prop in schema.get("properties", {}).items():
        options = [o for o in prop.get("anyOf", [prop]) if o.get("type") != "null"]
        base = dict(options[0]) if options else {}
        if any(o.get("type") == "number" for o in options):  # Decimal: number or numeric string
            base = {"type": "number"}
        clean = {key: value for key, value in {**base, **{k: v for k, v in prop.items() if k != "anyOf"}}.items()
                 if key in ("type", "description", "enum", "minimum", "maximum", "exclusiveMinimum",
                            "minLength", "maxLength", "format")}
        if "const" in base:
            clean["enum"] = [base["const"]]
        clean.setdefault("type", "string")
        if clean["type"] == "number":
            clean.pop("minLength", None)
            clean.pop("maxLength", None)
        properties[name] = clean
    parameters: dict = {"type": "object", "properties": properties}
    if schema.get("required"):
        parameters["required"] = schema["required"]
    return {"type": "function", "function": {"name": tool.name, "description": tool.description,
                                             "parameters": parameters}}
