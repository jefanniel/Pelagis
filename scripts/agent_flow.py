"""The whole buyer-agent flow on the command line, through the real HTTP
endpoints over the real database, as the frontend will drive it:

  draft -> create -> approve mandate -> worker tick -> approve proposals
  -> a bot outbids one -> worker tick (the agent re-plans) -> Jejak Agen

Needs a database seeded with `python -m scripts.seed_agent_demo --reset`,
PELAGIS_AGENT_ENABLED=1 and a configured provider. For Gemini:

  PELAGIS_AGENT_PROVIDER=gemini PELAGIS_GEMINI_MODEL=gemini-3.5-flash-lite \\
  PELAGIS_AGENT_ENABLED=1 python -m scripts.agent_flow

Every run creates a fresh mandate for buyer_dewi (cancel old ones with --reset
on the seed script). The bot bid is real: it lands on the lot like any bid.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from decimal import Decimal

from fastapi.testclient import TestClient

INSTRUCTION = ("Saya butuh tenggiri 50 kg buat restoran, maksimal 85rb per kilo, total jangan lebih dari "
               "4,5 juta, paling lambat lusa.")
BOT = "buyer_bot_3"


def _say(title: str) -> None:
    print(f"\n== {title} " + "=" * max(0, 70 - len(title)))


def _show_tick(report) -> None:
    if report.expired_proposals or report.expired_mandates:
        print(f"expired: {report.expired_proposals} proposal(s), mandates {report.expired_mandates}")
    for o in report.outcomes:
        if o.gate_failed:
            print(f"run {o.run_id[:8]}: skipped by gate ({o.gate_failed})")
            continue
        print(f"run {o.run_id[:8]}: {o.status} -> {o.terminal_action}; model calls {o.model_calls_ms} ms; "
              f"{o.input_tokens}/{o.output_tokens} tokens; run {o.latency_ms} ms")
        print(f"  agent: {o.message_to_user}")
        if o.error:
            print(f"  error: {o.error}")
    if not report.outcomes:
        print("no events to process")


def _show_queue(queue: list[dict]) -> None:
    for p in queue:
        lot = p.get("lot") or {}
        print(f"  {p['id'][:8]} {lot.get('id')}: {p['quantity_kg']} kg x Rp{p['price_per_kg']} = Rp{p['total']} "
              f"(highest now {lot.get('highest_per_kg')}, {lot.get('minutes_left')} min left)")
        print(f"      {p['reason']}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instruction", default=INSTRUCTION)
    parser.add_argument("--no-outbid", action="store_true", help="stop after approving the proposals")
    args = parser.parse_args()

    from apps.main_api.agent.runner import default_llm_factory
    from apps.main_api.agent.worker import tick
    from apps.main_api.config import MainSettings
    from apps.main_api.db.agent_repository import SqlAgentRepository
    from apps.main_api.db.lot_repository import SqlLotRepository
    from apps.main_api.db.session import session_factory
    from apps.main_api.errors import BidOutbid, LotClosed
    from apps.main_api.main import create_main_app
    from apps.main_api.ports import AppDependencies
    from apps.main_api.services.session import COOKIE_NAME, SessionService, SessionUser

    settings = MainSettings()
    if not settings.agent_enabled:
        print("PELAGIS_AGENT_ENABLED is off: the gate would skip every run.", file=sys.stderr)
        return 2
    factory = session_factory(settings)
    repo, lots = SqlAgentRepository(factory), SqlLotRepository(factory)
    llm_factory = default_llm_factory(settings)
    stub = object()  # the agent routes never touch the CV, species or image ports
    app = create_main_app(settings, AppDependencies(
        cv_client=stub, species_repo=stub, prediction_repo=stub, image_store=stub, embedder=stub,
        agent_repo=repo, session_service=SessionService()))
    api = TestClient(app)
    api.cookies.set(COOKIE_NAME, app.state.deps.session_service.dump(
        SessionUser(id="buyer_dewi", role="buyer", name="Dewi Anggraini", username="dewi")))

    def call(method: str, path: str, **kw) -> dict | list:
        r = api.request(method, f"/api/v1{path}", **kw)
        if r.status_code >= 400:
            raise SystemExit(f"{method} {path} -> {r.status_code}: {r.text}")
        return r.json()

    _say("1. draft from the buyer's words")
    print(f"buyer: {args.instruction}")
    t = time.perf_counter()
    draft = call("POST", "/mandates/draft", json={"instruction": args.instruction})
    print(f"draft in {(time.perf_counter() - t) * 1000:.0f} ms: {json.dumps(draft, ensure_ascii=False)}")
    if draft["missing"]:
        print(f"the buyer would fill {draft['missing']} in the form; stopping here.")
        return 1

    _say("2. buyer saves it, then approves (Gate 1)")
    mandate = call("POST", "/mandates", json={**draft["fields"], "instruction_text": args.instruction})
    mid = mandate["id"]
    print(f"{mid}: {mandate['status']}")
    mandate = call("POST", f"/mandates/{mid}/approve")
    print(f"{mid}: {mandate['status']}, events {[e.type for e in repo.events(mid)]}")

    _say("3. worker tick")
    _show_tick(tick(repo, settings, llm_factory))
    queue = call("GET", f"/bid-proposals?status=pending&mandate_id={mid}")
    print(f"approval queue ({len(queue)}):")
    _show_queue(queue)
    if not queue:
        return 0

    _say("4. buyer approves all (Gate 2, recheck each)")
    batch = call("POST", "/bid-proposals/approve-batch", json={"proposal_ids": [p["id"] for p in queue]})
    for r in batch["results"]:
        print(f"  {r['proposal_id'][:8]}: {r['result']} {r.get('failure_code') or ''} {r.get('message') or ''}")
    placed = [r["proposal"] for r in batch["results"] if r["result"] == "placed"]
    print(f"progress: {call('GET', f'/mandates/{mid}')['progress']}")
    if args.no_outbid or not placed:
        return 0

    _say("5. a bot outbids the buyer on one lot")
    target = placed[0]["lot"]["id"]
    amount = (lots.highest(target) or Decimal(placed[0]["price_per_kg"])) + Decimal("1000")
    try:
        lots.place_bid(target, BOT, amount)
        print(f"{BOT} bid Rp{amount}/kg on {target}; events now {[e.type for e in repo.events(mid)]}")
    except (BidOutbid, LotClosed) as exc:
        print(f"bot bid refused: {exc}")
        return 1

    _say("6. worker tick (the agent re-plans)")
    _show_tick(tick(repo, settings, llm_factory))
    queue = call("GET", f"/bid-proposals?status=pending&mandate_id={mid}")
    print(f"approval queue ({len(queue)}):")
    _show_queue(queue)

    _say("7. Jejak Agen")
    for run in call("GET", f"/mandates/{mid}/runs"):
        steps = [s.get("tool_name") or s["kind"] for s in run["steps"] if s["kind"] != "model_call"]
        print(f"  run {run['id'][:8]} {run['status']} {run.get('terminal_action')}: {steps}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
