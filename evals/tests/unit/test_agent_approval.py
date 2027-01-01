"""Gate 2 through the HTTP endpoints, on the in-memory store: approve places the
bid, every recheck failure is recorded with a readable reason and a
recheck_failed event, reject writes proposal_rejected, a batch decides each
proposal on its own."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from apps.main_api.agent.approval import rupiah
from apps.main_api.agent.tools import ToolContext, call_tool
from apps.main_api.agent.write_tools import AGENT_TOOLS
from apps.main_api.services.session import COOKIE_NAME, SessionService, SessionUser
from evals.agent_fakes import InMemoryAgentRepository
from evals.tests.unit.test_agent_core import NOW, RIVAL, SPECIES, _lot, _mandate

pytestmark = pytest.mark.unit

DEWI = SessionUser(id="buyer_dewi", role="buyer", name="Dewi", username="dewi")
OTHER = SessionUser(id="buyer_other", role="buyer", name="Other", username="other")
RIAN = SessionUser(id="op_rian", role="operator", name="Rian", username="rian")


@pytest.fixture
def repo():
    repo = InMemoryAgentRepository(SPECIES, start=NOW)
    repo.create_mandate(_mandate())
    repo.add_lot(_lot("a", kg="20"))
    repo.add_bid("a", RIVAL, "66000")
    repo.add_lot(_lot("b", kg="30", ends_in=timedelta(hours=5)))
    return repo


def _propose(repo, lot_id, price):
    ctx = ToolContext(repo=repo, mandate=repo.get_mandate("m1"), now=NOW, run_id=None)
    result = call_tool(ctx, AGENT_TOOLS, "propose_bid", {"lot_id": lot_id, "price_per_kg": price, "reason": "Cocok."})
    assert result["ok"], result
    return result["data"]["proposal_id"]


@pytest.fixture
def client(repo):
    from apps.main_api.main import create_main_app
    from apps.main_api.ports import AppDependencies

    stub = object()
    app = create_main_app(deps=AppDependencies(cv_client=stub, species_repo=stub, prediction_repo=stub,
                                               image_store=stub, embedder=stub, agent_repo=repo,
                                               session_service=SessionService()))
    app.state.clock = lambda: NOW

    def make(user):
        c = TestClient(app)
        c.cookies.set(COOKIE_NAME, app.state.deps.session_service.dump(user))
        return c

    return make


def _events(repo, kind):
    return [e for e in repo.events("m1") if e.type == kind]


def test_approve_places_the_bid(repo, client):
    pid = _propose(repo, "a", 70000)
    body = client(DEWI).post(f"/api/v1/bid-proposals/{pid}/approve").json()
    assert body["result"] == "placed" and body["proposal"]["status"] == "placed"
    assert body["proposal"]["lot"]["i_am_leading"] is True
    assert repo.get_lot("a").leader_buyer_id == "buyer_dewi" and repo.get_lot("a").highest_per_kg == 70000
    assert repo.get_proposal(pid).placed_bid_id is not None
    [touched] = repo.touched_lots("m1", "buyer_dewi")
    assert touched.lot_id == "a" and touched.buyer_max_bid == Decimal("70000")


def test_a_second_approval_is_409(repo, client):
    pid = _propose(repo, "a", 70000)
    c = client(DEWI)
    assert c.post(f"/api/v1/bid-proposals/{pid}/approve").status_code == 200
    second = c.post(f"/api/v1/bid-proposals/{pid}/approve")
    assert second.status_code == 409 and second.json()["status"] == "placed"
    assert len([b for _, b in repo.bids_ if b.buyer_id == "buyer_dewi"]) == 1


def test_outbid_before_approval_fails_the_recheck_with_a_readable_reason(repo, client):
    pid = _propose(repo, "a", 70000)
    repo.place_bid("a", RIVAL, "71000", NOW)
    body = client(DEWI).post(f"/api/v1/bid-proposals/{pid}/approve").json()
    assert (body["result"], body["failure_code"]) == ("failed_recheck", "OUTBID")
    assert body["message"] == "Keduluan bid lain Rp71.000/kg."
    assert body["proposal"]["failure"] == {"code": "OUTBID", "message": "Keduluan bid lain Rp71.000/kg."}
    [event] = _events(repo, "recheck_failed")
    assert event.payload == {"proposal_id": pid, "lot_id": "a", "failure_code": "OUTBID"}


@pytest.mark.parametrize("change,code", [
    (lambda repo: repo.set_mandate_status("m1", "paused"), "MANDATE_NOT_ACTIVE"),
    (lambda repo: repo.mandates.__setitem__("m1", replace(repo.mandates["m1"], deadline=NOW - timedelta(seconds=1))),
     "MANDATE_EXPIRED"),
    (lambda repo: repo.lots.__setitem__("a", replace(repo.lots["a"], status="closed")), "LOT_CLOSED"),
    (lambda repo: repo.add_bid("a", "buyer_dewi", "69000"), "ALREADY_LEADING"),
])
def test_recheck_failures(repo, client, change, code):
    pid = _propose(repo, "a", 70000)
    change(repo)
    body = client(DEWI).post(f"/api/v1/bid-proposals/{pid}/approve").json()
    assert (body["result"], body["failure_code"]) == ("failed_recheck", code)
    assert body["message"]  # always something the buyer can read
    assert repo.get_proposal(pid).status == "failed_recheck"


def test_expired_proposal_cannot_be_approved(repo, client):
    pid = _propose(repo, "a", 70000)
    repo.proposals_[pid] = replace(repo.proposals_[pid], expires_at=NOW - timedelta(seconds=1))
    body = client(DEWI).post(f"/api/v1/bid-proposals/{pid}/approve").json()
    assert body["failure_code"] == "PROPOSAL_EXPIRED"


def test_budget_is_rechecked_with_what_happened_since(repo, client):
    first = _propose(repo, "a", 70000)                 # 20 kg x 70,000 = 1,400,000
    c = client(DEWI)
    assert c.post(f"/api/v1/bid-proposals/{first}/approve").json()["result"] == "placed"
    second = _propose(repo, "b", 80000)                # 30 kg x 80,000 = 2,400,000; 3,800,000 of 4,000,000
    repo.add_bid("a", "buyer_dewi", "90000")           # a manual raise on the touched lot: +400,000 committed
    body = c.post(f"/api/v1/bid-proposals/{second}/approve").json()
    assert body["failure_code"] == "BUDGET_EXCEEDED" and "Anggaran" in body["message"]


def test_reject_writes_an_event_and_ends_the_proposal(repo, client):
    pid = _propose(repo, "b", 61000)
    c = client(DEWI)
    body = c.post(f"/api/v1/bid-proposals/{pid}/reject").json()
    assert body["result"] == "rejected" and body["proposal"]["status"] == "rejected_by_user"
    assert _events(repo, "proposal_rejected")[0].payload["proposal_id"] == pid
    assert c.post(f"/api/v1/bid-proposals/{pid}/approve").status_code == 409


def test_only_the_owner_can_decide(repo, client):
    pid = _propose(repo, "b", 61000)
    assert client(OTHER).post(f"/api/v1/bid-proposals/{pid}/approve").status_code == 404
    assert client(OTHER).post(f"/api/v1/bid-proposals/{pid}/reject").status_code == 404
    assert client(RIAN).post(f"/api/v1/bid-proposals/{pid}/approve").status_code == 403
    assert client(OTHER).get("/api/v1/bid-proposals").json() == []


def test_batch_decides_each_proposal_on_its_own(repo, client):
    ok_id = _propose(repo, "b", 61000)
    doomed = _propose(repo, "a", 70000)
    repo.place_bid("a", RIVAL, "75000", NOW)
    body = client(DEWI).post("/api/v1/bid-proposals/approve-batch",
                             json={"proposal_ids": [ok_id, doomed, "missing", ok_id]}).json()
    results = {r["proposal_id"]: r["result"] for r in body["results"]}
    assert results == {ok_id: "placed", doomed: "failed_recheck", "missing": "not_found"}
    assert (body["placed"], body["failed"]) == (1, 2)


def test_queue_shows_what_the_buyer_decides_on(repo, client):
    _propose(repo, "a", 70000)
    [item] = client(DEWI).get("/api/v1/bid-proposals?status=pending").json()
    assert (item["total"], item["price_per_kg"], item["quantity_kg"]) == ("1400000.00", "70000.00", "20")
    assert item["lot"]["minutes_left"] == 180 and item["lot"]["published_at"]
    assert item["lot"]["landed_at"] is None  # the card then says "Dipublikasikan"
    assert item["benchmark"]["source"] in ("pelagis_winning_prices", "lot_prices")
    assert client(DEWI).get("/api/v1/bid-proposals?status=bogus").status_code == 422


def test_approved_substitute_joins_the_mandate(repo, client):
    repo.mandates["m1"] = _mandate(allow_substitutes=True)
    ctx = ToolContext(repo=repo, mandate=repo.get_mandate("m1"), now=NOW)
    pid = call_tool(ctx, AGENT_TOOLS, "propose_substitute",
                    {"species_id": "species_kembung", "reason": "Disebut di kartu."})["data"]["proposal_id"]
    body = client(DEWI).post(f"/api/v1/bid-proposals/{pid}/approve").json()
    assert body["result"] == "placed" and body["proposal"]["verified"] is False
    assert repo.get_mandate("m1").species_set == ("species_tenggiri", "species_kembung")


def test_being_outbid_after_approval_wakes_the_agent(repo, client):
    pid = _propose(repo, "a", 70000)
    client(DEWI).post(f"/api/v1/bid-proposals/{pid}/approve")
    repo.place_bid("a", RIVAL, "72000", NOW)
    [event] = _events(repo, "outbid")
    assert event.payload["lot_id"] == "a" and event.payload["new_amount_per_kg"] == "72000"


def test_rupiah_formatting():
    assert rupiah(Decimal("86000")) == "Rp86.000"
    assert rupiah(Decimal("1675000.00")) == "Rp1.675.000"
    assert rupiah(Decimal("66000.50")) == "Rp66.000,50"


def test_queue_carries_the_landing_time_when_the_operator_entered_one(repo, client):
    from dataclasses import replace
    landed = NOW - timedelta(hours=2)
    repo.lots["a"] = replace(repo.lots["a"], landed_at=landed)
    _propose(repo, "a", 70000)
    [item] = client(DEWI).get("/api/v1/bid-proposals?status=pending").json()
    assert item["lot"]["landed_at"] == landed.isoformat()


def test_each_approval_reads_the_clock_when_it_runs(repo, client):
    # A batch takes time: a lot that closes while earlier proposals are placed gets no late bid.
    repo.add_lot(_lot("late", kg="10", ends_in=timedelta(minutes=7)))
    first, late = _propose(repo, "b", 61000), _propose(repo, "late", 61000)
    ticks = iter(NOW + timedelta(minutes=5 * i) for i in range(100))
    client_ = client(DEWI)
    client_.app.state.clock = lambda: next(ticks)
    body = client_.post("/api/v1/bid-proposals/approve-batch", json={"proposal_ids": [first, late]}).json()
    results = {r["proposal_id"]: r["result"] for r in body["results"]}
    assert results == {first: "placed", late: "failed_recheck"}
    assert repo.proposals_[late].failure_code in ("LOT_CLOSED", "PROPOSAL_EXPIRED")  # it expires with its lot
    assert [b.buyer_id for b in repo._lot_bids("late")] == []


# --- events that wake the agent (review finding 7) ----------------------------------------

def test_an_approved_substitute_wakes_the_agent(repo, client):
    repo.mandates["m1"] = _mandate(allow_substitutes=True)
    ctx = ToolContext(repo=repo, mandate=repo.get_mandate("m1"), now=NOW)
    pid = call_tool(ctx, AGENT_TOOLS, "propose_substitute",
                    {"species_id": "species_kembung", "reason": "Disebut di kartu."})["data"]["proposal_id"]
    client(DEWI).post(f"/api/v1/bid-proposals/{pid}/approve")
    [event] = _events(repo, "substitute_approved")
    assert event.payload == {"proposal_id": pid, "substitute_species_id": "species_kembung"}


def test_a_refused_substitute_writes_no_wake_up(repo, client):
    repo.mandates["m1"] = _mandate(allow_substitutes=True)
    ctx = ToolContext(repo=repo, mandate=repo.get_mandate("m1"), now=NOW)
    pid = call_tool(ctx, AGENT_TOOLS, "propose_substitute",
                    {"species_id": "species_kembung", "reason": "Disebut di kartu."})["data"]["proposal_id"]
    repo.mandates["m1"] = _mandate(allow_substitutes=False)
    assert client(DEWI).post(f"/api/v1/bid-proposals/{pid}/approve").json()["result"] == "failed_recheck"
    assert _events(repo, "substitute_approved") == []


def test_expired_proposals_wake_their_active_mandate_once(repo):
    first, second = _propose(repo, "a", 70000), _propose(repo, "b", 65000)
    assert repo.expire_proposals(NOW + timedelta(hours=6)) == 2
    [event] = _events(repo, "proposal_expired")
    assert sorted(event.payload["proposal_ids"]) == sorted([first, second])
    assert sorted(event.payload["lot_ids"]) == ["a", "b"]
    assert repo.expire_proposals(NOW + timedelta(hours=7)) == 0
    assert len(_events(repo, "proposal_expired")) == 1


def test_expiry_does_not_wake_a_paused_mandate(repo):
    _propose(repo, "a", 70000)
    repo.set_mandate_status("m1", "paused")
    assert repo.expire_proposals(NOW + timedelta(hours=6)) == 1
    assert _events(repo, "proposal_expired") == []


# --- the remaining kg is rechecked: both lots were fine to propose, not both to place -------

def _thirties(repo, target="35"):
    repo.mandates["m1"] = _mandate(target_kg=Decimal(target))
    repo.add_lot(_lot("c", kg="30"))
    repo.add_lot(_lot("d", kg="30"))
    return _propose(repo, "c", 60000), _propose(repo, "d", 60000)


def test_two_30_kg_proposals_for_35_kg_place_only_one(repo, client):
    first, second = _thirties(repo)
    body = client(DEWI).post("/api/v1/bid-proposals/approve-batch", json={"proposal_ids": [first, second]}).json()
    assert [r["result"] for r in body["results"]] == ["placed", "failed_recheck"]
    refused = body["results"][1]
    assert refused["failure_code"] == "TARGET_EXCEEDED"
    assert refused["message"] == "Target mandat tinggal 5 kg, lot 30 kg ini terlalu jauh melebihinya."
    assert repo.get_lot("d").leader_buyer_id is None
    assert _events(repo, "recheck_failed")[0].payload["failure_code"] == "TARGET_EXCEEDED"


@pytest.mark.parametrize("target,placed", [
    ("60", True),     # both fit
    ("45", True),     # 15 kg short or 15 kg over: as close, so allowed
    ("44.9", False),  # 14.9 kg short beats 15.1 kg over
])
def test_one_lot_may_go_over_only_when_that_lands_as_close(repo, client, target, placed):
    first, second = _thirties(repo, target)
    c = client(DEWI)
    assert c.post(f"/api/v1/bid-proposals/{first}/approve").json()["result"] == "placed"
    body = c.post(f"/api/v1/bid-proposals/{second}/approve").json()
    assert (body["result"] == "placed") is placed
    if not placed:
        assert "tinggal 14,9 kg" in body["message"]


def test_nothing_is_placed_once_the_target_is_covered(repo, client):
    first, second = _thirties(repo)
    c = client(DEWI)
    c.post(f"/api/v1/bid-proposals/{first}/approve")
    repo.mandates["m1"] = replace(repo.mandates["m1"], target_kg=Decimal("30"))
    body = c.post(f"/api/v1/bid-proposals/{second}/approve").json()
    assert body["failure_code"] == "TARGET_EXCEEDED" and "sudah tercakup" in body["message"]


def test_losing_the_first_lot_frees_its_kg_for_the_second(repo, client):
    first, second = _thirties(repo)
    c = client(DEWI)
    c.post(f"/api/v1/bid-proposals/{first}/approve")
    repo.place_bid("c", RIVAL, "61000", NOW)
    assert c.post(f"/api/v1/bid-proposals/{second}/approve").json()["result"] == "placed"
