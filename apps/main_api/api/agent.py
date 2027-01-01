"""Buyer agent endpoints (docs/agent-plan.md section 2).

Every route is buyer-only, and another buyer's mandate or proposal answers
404, exactly like a missing one. Approval (Gate 2) is the only path from a
proposal to a bid; its transaction lives in the agent store.
"""

from __future__ import annotations

import math
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from apps.main_api.agent.accounting import mandate_status
from apps.main_api.agent.approval import Decision, ProposalNotFound, ProposalNotPending
from apps.main_api.agent.drafting import DraftUnavailable, draft_mandate
from apps.main_api.agent.push import allowed_endpoint
from apps.main_api.agent.draft_limits import DraftBusy, DraftLimiter, DraftRateLimited
from apps.main_api.agent.records import MandateRecord
from apps.main_api.errors import MandateNotFound
from apps.main_api.services.session import current_user, require_role

router = APIRouter(prefix="/api/v1")
PROPOSAL_STATUSES = ("pending", "placed", "rejected_by_user", "failed_recheck", "expired")


def _now(request: Request) -> datetime:
    """The request's clock. Tests pin it through app.state.clock."""
    clock = getattr(request.app.state, "clock", None)
    return clock() if clock else datetime.now(timezone.utc)


def _owned_mandate(request: Request, mandate_id: str):
    user = require_role(request, "buyer")
    repo = request.app.state.deps.agent_repo
    mandate = repo.get_mandate(mandate_id)
    if mandate is None or mandate.buyer_id != user.id:
        raise MandateNotFound(mandate_id)
    return repo, mandate


def _iso(value):
    return None if value is None else value.isoformat()


def _without_raw_errors(value):
    """A step result without exception texts. Those can name internal hosts and
    settings, and they are saved as plain strings: on a failed model call, on
    each attempt and on a fallback. A tool's own refusal is an object with a
    code and a message, and stays."""
    if isinstance(value, dict):
        return {key: _without_raw_errors(item) for key, item in value.items()
                if not (key == "error" and isinstance(item, str))}
    if isinstance(value, list):
        return [_without_raw_errors(item) for item in value]
    return value


def _failure(run) -> str | None:
    """What kind of problem a run had: timeout, provider or internal. The text
    itself is for the server log, which names the run id. Worked out on read, so
    runs saved earlier are covered too."""
    if not run.error:
        return None
    if run.error.startswith("run timed out"):
        return "timeout"
    return run.failure_kind or "internal"


def _step(step) -> dict:
    body = {
        "index": step.step_index,
        "kind": step.kind,
        "tool_name": step.tool_name,
        "status": step.status,
        "rejection_code": step.rejection_code,
        "latency_ms": step.latency_ms,
        "at": _iso(step.created_at),
    }
    if step.kind == "screener":
        # The flagged-text moment: which field, which rules, and a short
        # excerpt. The model never saw this text; the buyer can.
        hit = step.result or {}
        body["screener"] = {"source": hit.get("source"), "rules": hit.get("rules") or [],
                            "excerpt": hit.get("excerpt"), "action": hit.get("action"),
                            "revoked": hit.get("revoked", True)}  # older steps all revoked
    else:
        body["args"] = step.args
        body["result"] = _without_raw_errors(step.result)
    return body


def _lot_ids(event, steps) -> list[str]:
    """The lots a run is about: its event's and those its tool calls named."""
    payload = event.payload if event else {}
    ids = [*(payload.get("lot_ids") or []), payload.get("lot_id")]
    ids += [(step.args or {}).get("lot_id") for step in steps]
    return [i for i in dict.fromkeys(ids) if isinstance(i, str) and i]


def _lot_names(repo, ids, cache: dict) -> dict:
    """Species, kg and landing point per lot, so Jejak Agen can say "20 kg tenggiri, PPI Muara Angke"."""
    for lot_id in ids:
        if lot_id not in cache:
            lot = repo.get_lot(lot_id)
            cache[lot_id] = None if lot is None else {
                "species_id": lot.species_id, "quantity_kg": str(lot.quantity_kg),
                "landing_point": lot.landing_point_name}
    return {i: cache[i] for i in ids if cache[i] is not None}


@router.get("/mandates/{mandate_id}/runs")
def list_runs(mandate_id: str, request: Request) -> list[dict]:
    """Jejak Agen: every run of the mandate, newest first, each with its gate result and steps."""
    repo, mandate = _owned_mandate(request, mandate_id)
    runs = sorted(repo.runs(mandate.id), key=lambda run: run.started_at, reverse=True)
    steps = repo.steps([run.id for run in runs])
    events = {e.id: e for e in repo.events(mandate.id)}
    names: dict = {}
    return [
        {
            "id": run.id,
            "event_id": run.event_id,
            "event": None if run.event_id not in events else {
                "type": events[run.event_id].type, "payload": events[run.event_id].payload,
                "at": _iso(events[run.event_id].created_at)},
            "status": run.status,
            "gate": run.gate_result,
            "terminal_action": run.terminal_action,
            "message_to_user": run.message_to_user,
            "model": run.model,
            "input_tokens": run.input_tokens,
            "output_tokens": run.output_tokens,
            "cost_usd": None if run.cost_usd is None else str(run.cost_usd),
            "latency_ms": run.latency_ms,
            "failure": _failure(run),
            "started_at": _iso(run.started_at),
            "finished_at": _iso(run.finished_at),
            "screener_flagged": any(step.kind == "screener" for step in steps[run.id]),
            "steps": [_step(step) for step in steps[run.id]],
            "lots": _lot_names(repo, _lot_ids(events.get(run.event_id), steps[run.id]), names),
        }
        for run in runs
    ]


# --- Gate 2: proposals ---------------------------------------------------------------

def _money(value):
    return None if value is None else str(value)


def _proposal_view(repo, proposal, now: datetime) -> dict:
    evidence = proposal.evidence or {}
    recheck = evidence.get("recheck") or {}
    body = {
        "id": proposal.id,
        "kind": proposal.kind,
        "mandate_id": proposal.mandate_id,
        "status": proposal.status,
        "reason": proposal.reason,
        "failure": {"code": proposal.failure_code, "message": recheck.get("message")} if proposal.failure_code else None,
        "expires_at": _iso(proposal.expires_at),
        "created_at": _iso(proposal.created_at),
        "decided_at": _iso(proposal.decided_at),
    }
    if proposal.kind == "substitute":
        body["substitute_species_id"] = proposal.substitute_species_id
        body["verified"] = bool(evidence.get("substitutes_verified"))
        return body
    lot = repo.get_lot(proposal.lot_id)
    body.update({
        "price_per_kg": _money(proposal.price_per_kg),
        "quantity_kg": _money(proposal.quantity_kg),
        "total": _money(proposal.total),
        "benchmark": evidence.get("benchmark"),
        "lot": None if lot is None else {
            "id": lot.id,
            "species_id": lot.species_id,
            "status": lot.status,
            "landing_point": lot.landing_point_name,
            "highest_per_kg": _money(lot.highest_per_kg),
            "i_am_leading": lot.leader_buyer_id == proposal.buyer_id,
            "auction_ends_at": _iso(lot.auction_ends_at),
            "minutes_left": max(0, math.floor((lot.auction_ends_at - now).total_seconds() / 60)),
            # The card shows "Didaratkan" when the operator entered a landing time, else the publish time.
            "published_at": _iso(lot.auction_starts_at),
            "landed_at": _iso(lot.landed_at),
        },
    })
    return body


def _decision_view(repo, decision: Decision, now: datetime) -> dict:
    return {"result": decision.outcome, "failure_code": decision.failure_code, "message": decision.message,
            "proposal": _proposal_view(repo, decision.proposal, now)}


@router.get("/bid-proposals")
def list_proposals(request: Request, status: Literal[PROPOSAL_STATUSES] | None = Query(default=None),
                   mandate_id: str | None = None) -> list[dict]:
    """The approval queue (status=pending) and proposal history, soonest expiry first."""
    user = require_role(request, "buyer")
    repo, now = request.app.state.deps.agent_repo, _now(request)
    return [_proposal_view(repo, p, now) for p in repo.buyer_proposals(user.id, status=status, mandate_id=mandate_id)]


@router.post("/bid-proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: str, request: Request) -> dict:
    """Gate 2. 200 with result `placed` or `failed_recheck` (and why); 409 when no longer pending."""
    user = require_role(request, "buyer")
    repo = request.app.state.deps.agent_repo
    # The clock, not a reading: the store reads it once its locks are held.
    decision = repo.approve_proposal(proposal_id, user.id, lambda: _now(request))
    return _decision_view(repo, decision, _now(request))


@router.post("/bid-proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: str, request: Request) -> dict:
    user = require_role(request, "buyer")
    repo, now = request.app.state.deps.agent_repo, _now(request)
    return _decision_view(repo, repo.reject_proposal(proposal_id, user.id, now), now)


class BatchApproval(BaseModel):
    proposal_ids: list[str] = Field(min_length=1, max_length=20)


@router.post("/bid-proposals/approve-batch")
def approve_batch(payload: BatchApproval, request: Request) -> dict:
    """Each proposal in its own transaction, in the order given; one failure never undoes another."""
    user = require_role(request, "buyer")
    repo = request.app.state.deps.agent_repo
    results = []
    for proposal_id in dict.fromkeys(payload.proposal_ids):  # a repeated id is approved once
        try:
            # Each approval reads the clock under its own locks: a batch takes time.
            decision = repo.approve_proposal(proposal_id, user.id, lambda: _now(request))
            results.append({"proposal_id": proposal_id, **_decision_view(repo, decision, _now(request))})
        except ProposalNotFound:
            results.append({"proposal_id": proposal_id, "result": "not_found"})
        except ProposalNotPending as exc:
            results.append({"proposal_id": proposal_id, "result": "not_pending", "status": exc.status})
    return {"results": results,
            "placed": sum(r["result"] == "placed" for r in results),
            "failed": sum(r["result"] != "placed" for r in results)}


# --- mandates --------------------------------------------------------------------------

def _mandate_view(repo, mandate: MandateRecord, now: datetime, *, detail: bool = False) -> dict:
    status = mandate_status(mandate, repo.touched_lots(mandate.id, mandate.buyer_id), repo.proposals(mandate.id),
                            repo.count_counted_runs(mandate.id), now)
    body = {
        "id": mandate.id,
        "status": mandate.status,
        "species_id": mandate.species_id,
        "substitute_species_ids": list(mandate.substitute_species_ids),
        "target_kg": str(mandate.target_kg),
        "max_price_per_kg": str(mandate.max_price_per_kg),
        "budget_total": str(mandate.budget_total),
        "deadline": _iso(mandate.deadline),
        "allow_substitutes": mandate.allow_substitutes,
        "max_turns": mandate.max_turns,
        "approved_at": _iso(mandate.approved_at),
        "created_at": _iso(mandate.created_at),
        "progress": status.as_dict(),
        "pending_proposals": sum(p.status == "pending" for p in repo.proposals(mandate.id)),
    }
    if detail:
        body["instruction_text"] = mandate.instruction_text
        said = [r for r in repo.runs(mandate.id) if r.message_to_user]
        last = said[-1] if said else None
        question = None
        if last is not None:
            finish = [st for st in repo.steps([last.id])[last.id]
                      if st.tool_name == "finish_turn" and st.status == "ok"]
            question = (finish[-1].args or {}).get("question") if finish else None
        body["last_message"] = None if last is None else {
            "run_id": last.id, "terminal_action": last.terminal_action, "text": last.message_to_user,
            "question": question, "at": _iso(last.finished_at or last.started_at)}
    return body


def _draft_llm(request: Request):
    """The injected model (tests), else the configured agent provider."""
    deps = request.app.state.deps
    if deps.agent_llm is not None:
        return deps.agent_llm
    from apps.main_api.agent.llm import AgentLLMUnavailable, make_agent_llm

    try:
        return make_agent_llm(request.app.state.settings, session_id=f"pelagis-draft-{uuid4().hex[:12]}")
    except AgentLLMUnavailable as exc:
        raise DraftUnavailable(str(exc)) from exc


class DraftRequest(BaseModel):
    instruction: str = Field(min_length=3, max_length=1000)


_DRAFT_LIMITER_LOCK = threading.Lock()


def _draft_limiter(request: Request) -> DraftLimiter:
    """One limiter per app, rebuilt if the settings it was made from change."""
    settings = request.app.state.settings
    key = (getattr(settings, "agent_draft_concurrency", 2), getattr(settings, "agent_draft_rate_per_buyer", 6),
           getattr(settings, "agent_draft_rate_window_seconds", 600))
    with _DRAFT_LIMITER_LOCK:
        limiter = getattr(request.app.state, "draft_limiter", None)
        if limiter is None or limiter.key != key:
            limiter = request.app.state.draft_limiter = DraftLimiter(*key)
        return limiter


def _unavailable(reason: str) -> HTTPException:
    return HTTPException(status_code=503, detail={
        "code": "DRAFT_UNAVAILABLE", "message": "Draf otomatis tidak tersedia. Isi formulir secara manual.",
        "reason": reason})


@router.post("/mandates/draft")
def draft(payload: DraftRequest, request: Request) -> dict:
    """Proposed fields from the buyer's words. Stores nothing. 503 when no model
    is available or the agent kill switch is off; 429 when too many drafts run
    at once or this buyer asked for too many lately (agent/draft_limits.py)."""
    user = require_role(request, "buyer")
    settings = request.app.state.settings
    if settings is not None and not settings.agent_enabled:
        raise _unavailable("PELAGIS_AGENT_ENABLED is off")
    repo = request.app.state.deps.agent_repo
    try:
        with _draft_limiter(request).slot(user.id):
            return draft_mandate(_draft_llm(request), payload.instruction, repo.list_species(), _now(request))
    except DraftBusy as exc:
        raise HTTPException(status_code=429, headers={"Retry-After": "15"}, detail={
            "code": "DRAFT_BUSY", "message": "Banyak draf sedang dibuat. Coba lagi sebentar lagi, "
            "atau isi formulir secara manual."}) from exc
    except DraftRateLimited as exc:
        raise HTTPException(status_code=429, headers={"Retry-After": str(exc.retry_after)}, detail={
            "code": "DRAFT_RATE_LIMITED", "message": "Terlalu banyak permintaan draf. Coba lagi nanti, "
            "atau isi formulir secara manual."}) from exc
    except DraftUnavailable as exc:
        raise _unavailable(str(exc)) from exc


class MandateCreate(BaseModel):
    species_id: str = Field(min_length=1, max_length=120)
    target_kg: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    max_price_per_kg: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    budget_total: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    deadline: datetime
    allow_substitutes: bool = False
    max_turns: int = Field(default=20, ge=1, le=50)
    instruction_text: str | None = Field(default=None, max_length=1000)


@router.post("/mandates", status_code=201)
def create_mandate(payload: MandateCreate, request: Request) -> dict:
    """Saves the buyer-checked fields as a `draft`; the agent does nothing until /approve."""
    user = require_role(request, "buyer")
    repo, now = request.app.state.deps.agent_repo, _now(request)
    if payload.deadline.tzinfo is None:
        raise HTTPException(status_code=422, detail="deadline needs a timezone offset")
    if payload.deadline <= now:
        raise HTTPException(status_code=422, detail="deadline must be in the future")
    if payload.species_id not in {s.id for s in repo.list_species()}:
        raise HTTPException(status_code=422, detail=f"unknown species {payload.species_id!r}")
    mandate = repo.create_mandate(MandateRecord(
        id=f"mandate_{uuid4().hex[:16]}", buyer_id=user.id, status="draft", **payload.model_dump()))
    return _mandate_view(repo, mandate, now, detail=True)


@router.get("/mandates")
def list_mandates(request: Request) -> list[dict]:
    user = require_role(request, "buyer")
    repo, now = request.app.state.deps.agent_repo, _now(request)
    return [_mandate_view(repo, m, now) for m in repo.list_mandates(user.id)]


@router.get("/mandates/{mandate_id}")
def get_mandate(mandate_id: str, request: Request) -> dict:
    repo, mandate = _owned_mandate(request, mandate_id)
    return _mandate_view(repo, mandate, _now(request), detail=True)


def _transition(request: Request, mandate_id: str, action: str) -> dict:
    repo, mandate = _owned_mandate(request, mandate_id)
    now = _now(request)
    if action in ("approve", "resume") and mandate.deadline <= now:
        raise HTTPException(status_code=409, detail={"code": "MANDATE_EXPIRED", "message": "Tenggat mandat sudah lewat."})
    return _mandate_view(repo, repo.transition_mandate(mandate_id, action, now), now, detail=True)


@router.post("/mandates/{mandate_id}/approve")
def approve_mandate(mandate_id: str, request: Request) -> dict:
    """Gate 1: the agent may start. Writes `mandate_approved` in the same transaction."""
    return _transition(request, mandate_id, "approve")


@router.post("/mandates/{mandate_id}/pause")
def pause_mandate(mandate_id: str, request: Request) -> dict:
    return _transition(request, mandate_id, "pause")


@router.post("/mandates/{mandate_id}/resume")
def resume_mandate(mandate_id: str, request: Request) -> dict:
    """Back to active, with a fresh `mandate_resumed` event so the agent looks again."""
    return _transition(request, mandate_id, "resume")


@router.post("/mandates/{mandate_id}/cancel")
def cancel_mandate(mandate_id: str, request: Request) -> dict:
    """Final. Pending proposals of the mandate expire with it."""
    return _transition(request, mandate_id, "cancel")


# --- settings the agent pages need, and web push ----------------------------------------

@router.get("/agent/settings")
def agent_settings(request: Request) -> dict:
    """Public: whether demo controls and push exist on this deployment."""
    settings = request.app.state.settings
    key = getattr(settings, "vapid_public_key", "") if settings is not None else ""
    has_private = bool(settings and settings.vapid_private_key.get_secret_value())
    return {"demo_mode": bool(settings and settings.agent_demo_mode),
            "demo_reset": bool(settings and settings.demo_data),
            "push_public_key": key if key and has_private else None}


@router.get("/push/vapid-public-key")
def vapid_public_key(request: Request) -> dict:
    key = agent_settings(request)["push_public_key"]
    if key is None:
        raise HTTPException(status_code=404, detail="web push is not configured")
    return {"public_key": key}


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=10, max_length=200)
    auth: str = Field(min_length=10, max_length=100)


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000, pattern=r"^https://")
    keys: PushKeys


class PushSubscriptionOut(BaseModel):
    endpoint: str = Field(min_length=1, max_length=1000)


@router.post("/push-subscriptions", status_code=204)
def subscribe(payload: PushSubscriptionIn, request: Request) -> None:
    """Only a browser push service's URL (agent/push.py PUSH_HOSTS): the server
    later POSTs to it. A buyer keeps their newest five devices."""
    user = require_role(request, "buyer")
    if not allowed_endpoint(payload.endpoint):
        raise HTTPException(status_code=422, detail="endpoint is not a known web push service")
    request.app.state.deps.agent_repo.save_push_subscription(user.id, payload.endpoint, payload.keys.model_dump())


@router.delete("/push-subscriptions", status_code=204)
def unsubscribe(payload: PushSubscriptionOut, request: Request) -> None:
    user = require_role(request, "buyer")
    request.app.state.deps.agent_repo.delete_push_subscription(user.id, payload.endpoint)


# --- demo mode (spec section 15) ---------------------------------------------------------

DEMO_BOT = "buyer_bot_demo"


@router.post("/demo/outbid/{lot_id}")
def demo_outbid(lot_id: str, request: Request) -> dict:
    """A bot buyer bids Rp1.000/kg above both the current highest bid and any
    pending proposal on the lot. After an approval it is "outbid" (the agent
    re-plans); before one it is "beaten to it" (approval fails its recheck).
    Demo mode only: 404 otherwise, as if the route did not exist."""
    settings = request.app.state.settings
    if settings is None or not settings.agent_demo_mode:
        raise HTTPException(status_code=404, detail="Not Found")
    require_role(request, "buyer")
    deps = request.app.state.deps
    lot = deps.agent_repo.get_lot(lot_id)
    if lot is None:
        raise HTTPException(status_code=404, detail=f"no lot {lot_id}")
    pending = [p.price_per_kg for p in deps.agent_repo.proposals_for_lot(lot_id) if p.status == "pending"]
    floor = max([lot.highest_per_kg or lot.starting_price_per_kg, *pending])
    amount = floor + Decimal("1000")
    deps.lot_repo.place_bid(lot_id, DEMO_BOT, amount)
    return {"lot_id": lot_id, "bot": DEMO_BOT, "amount_per_kg": str(amount)}


# A reset rewrites the whole marketplace, so one visitor cannot keep the
# others in an endless reset loop.
DEMO_RESET_COOLDOWN_SECONDS = 60
_reset_lock = threading.Lock()


@router.post("/demo/reset")
def demo_reset(request: Request) -> dict:
    """Put the demo deployment back to its seed state (services/demo_data.py).
    Any signed-in user may, since the demo logins are public. Only with
    PELAGIS_DEMO_DATA on: 404 otherwise, as if the route did not exist."""
    settings = request.app.state.settings
    if settings is None or not settings.demo_data:
        raise HTTPException(status_code=404, detail="Not Found")
    current_user(request)
    with _reset_lock:
        last = getattr(request.app.state, "demo_last_reset", None)
        wait = (last or 0) + DEMO_RESET_COOLDOWN_SECONDS - time.monotonic()
        if last is not None and wait > 0:
            raise HTTPException(status_code=429, detail=f"demo was just reset; try again in {math.ceil(wait)} s",
                                headers={"Retry-After": str(math.ceil(wait))})
        reset = getattr(request.app.state, "demo_reset", None)
        if reset is None:
            from apps.main_api.services.demo_data import reset_demo

            factory = request.app.state.deps.session_factory
            reset = lambda: reset_demo(factory)  # noqa: E731
        result = reset()
        request.app.state.demo_last_reset = time.monotonic()
    return result
