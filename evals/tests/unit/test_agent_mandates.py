"""Mandate endpoints: draft (one model call, nothing stored, code validates
every field), create as draft, Gate 1 approve, pause/resume/cancel with their
events, and the detail view."""

from datetime import timedelta

import pytest
from langchain_core.messages import AIMessage

from apps.main_api.agent.drafting import validate_draft
from evals.tests.unit.test_agent_approval import DEWI, OTHER, RIAN, _propose, client, repo  # noqa: F401
from evals.tests.unit.test_agent_core import NOW, SPECIES
from evals.tests.unit.test_agent_runner import ScriptedLLM

pytestmark = pytest.mark.unit

BODY = {"species_id": "species_tenggiri", "target_kg": "50", "max_price_per_kg": "85000",
        "budget_total": "4000000", "deadline": (NOW + timedelta(days=3)).isoformat()}


def _draft_reply(**args):
    full = {"species_id": None, "target_kg": None, "max_price_per_kg": None, "budget_total": None,
            "deadline": None, "allow_substitutes": False, "note": None, **args}
    return AIMessage(content="", tool_calls=[{"name": "submit_mandate_draft", "args": full, "id": "c1"}])


def _with_llm(client_factory, repo, llm):
    c = client_factory(DEWI)
    c.app.state.deps.agent_llm = llm
    return c


def test_draft_returns_validated_fields_and_stores_nothing(repo, client):
    llm = ScriptedLLM([_draft_reply(species_id="species_tenggiri", target_kg=50, max_price_per_kg=85000,
                                    deadline=(NOW + timedelta(days=2)).isoformat())])
    before = dict(repo.mandates)
    body = _with_llm(client, repo, llm).post(
        "/api/v1/mandates/draft", json={"instruction": "Cari tenggiri 50 kg, maks 85rb/kg, sampai lusa"}).json()
    assert body["fields"]["species_id"] == "species_tenggiri" and body["fields"]["target_kg"] == "50.000"
    assert body["missing"] == ["budget_total"]  # never invented
    assert repo.mandates == before
    assert llm.bound[0]["function"]["name"] == "submit_mandate_draft"
    sent = llm.seen[0][1].content
    assert "Cari tenggiri" in sent and "2026" in sent  # the current time is given, for relative dates


def test_draft_without_a_model_is_503_and_the_form_still_works(repo, client):
    c = _with_llm(client, repo, ScriptedLLM([AIMessage(content="Maaf.")]))
    r = c.post("/api/v1/mandates/draft", json={"instruction": "tenggiri 50 kg"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "DRAFT_UNAVAILABLE"
    assert c.post("/api/v1/mandates", json=BODY).status_code == 201


def test_draft_validation_drops_what_does_not_hold():
    out = validate_draft({"species_id": "species_hiu", "target_kg": -5, "max_price_per_kg": "85.000x",
                          "budget_total": 1000, "deadline": (NOW - timedelta(days=1)).isoformat(),
                          "allow_substitutes": "yes", "note": None}, SPECIES, NOW)
    assert out["fields"] == {"species_id": None, "target_kg": None, "max_price_per_kg": None,
                             "budget_total": "1000.00", "deadline": None, "allow_substitutes": False}
    assert len(out["warnings"]) == 2  # past deadline, unknown species


def test_draft_warns_when_the_budget_cannot_reach_the_target():
    out = validate_draft({"species_id": "species_tenggiri", "target_kg": 50, "max_price_per_kg": 85000,
                          "budget_total": 1000000, "deadline": "2026-12-25T23:59:00+07:00", "note": "null"},
                         SPECIES, NOW)
    assert out["missing"] == [] and len(out["warnings"]) == 1 and "Anggaran" in out["warnings"][0]


def test_create_is_a_draft_and_the_agent_waits_for_approval(repo, client):
    c = client(DEWI)
    created = c.post("/api/v1/mandates", json={**BODY, "instruction_text": "50 kg tenggiri"}).json()
    assert created["status"] == "draft" and created["progress"]["remaining_kg"] == "50.000"
    assert [e.type for e in repo.events(created["id"])] == []
    approved = c.post(f"/api/v1/mandates/{created['id']}/approve").json()
    assert approved["status"] == "active" and approved["approved_at"]
    assert [e.type for e in repo.events(created["id"])] == ["mandate_approved"]
    assert c.post(f"/api/v1/mandates/{created['id']}/approve").status_code == 409


@pytest.mark.parametrize("change,code", [
    ({"deadline": (NOW - timedelta(hours=1)).isoformat()}, 422),
    ({"deadline": "2026-12-25T10:00:00"}, 422),
    ({"species_id": "species_hiu"}, 422),
    ({"budget_total": "0"}, 422),
    ({"max_turns": 99}, 422),
])
def test_create_rejects_bad_fields(client, change, code):
    assert client(DEWI).post("/api/v1/mandates", json={**BODY, **change}).status_code == code


def test_pause_resume_cancel(repo, client):
    pid = _propose(repo, "a", 70000)
    c = client(DEWI)
    assert c.post("/api/v1/mandates/m1/resume").status_code == 409  # only from paused
    assert c.post("/api/v1/mandates/m1/pause").json()["status"] == "paused"
    assert c.post("/api/v1/mandates/m1/resume").json()["status"] == "active"
    assert [e.type for e in repo.events("m1")] == ["mandate_resumed"]
    cancelled = c.post("/api/v1/mandates/m1/cancel").json()
    assert cancelled["status"] == "cancelled" and cancelled["pending_proposals"] == 0
    assert repo.get_proposal(pid).status == "expired"
    assert c.post("/api/v1/mandates/m1/resume").status_code == 409


def test_resume_after_the_deadline_is_refused(repo, client):
    c = client(DEWI)
    c.post("/api/v1/mandates/m1/pause")
    c.app.state.clock = lambda: NOW + timedelta(days=30)
    r = c.post("/api/v1/mandates/m1/resume")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "MANDATE_EXPIRED"


def test_detail_has_progress_and_the_last_agent_message(repo, client):
    _propose(repo, "a", 70000)
    run = repo.record_run("m1", None, "running", {})
    repo.record_step(run.id, 0, "tool_call", "ok", tool_name="finish_turn",
                     args={"action": "ask_user", "message_to_user": "Perlu konfirmasi.", "question": "Boleh kembung?"})
    repo.finish_run(run.id, "completed", terminal_action="ask_user", message_to_user="Perlu konfirmasi.")
    body = client(DEWI).get("/api/v1/mandates/m1").json()
    assert body["progress"]["kg_pending"] == "20.000" and body["pending_proposals"] == 1
    assert body["last_message"]["text"] == "Perlu konfirmasi." and body["last_message"]["question"] == "Boleh kembung?"
    assert [m["id"] for m in client(DEWI).get("/api/v1/mandates").json()] == ["m1"]


def test_ownership(client):
    assert client(OTHER).get("/api/v1/mandates/m1").status_code == 404
    assert client(OTHER).post("/api/v1/mandates/m1/pause").status_code == 404
    assert client(OTHER).get("/api/v1/mandates").json() == []
    assert client(RIAN).post("/api/v1/mandates", json=BODY).status_code == 403


# --- draft limits (review finding 9) ------------------------------------------------------

def _draft_settings(c, **overrides):
    from apps.main_api.config import MainSettings

    c.app.state.settings = MainSettings(_env_file=None, database_url="sqlite://", **{"agent_enabled": True, **overrides})


def _ok_reply():
    return _draft_reply(species_id="species_tenggiri", target_kg=50)


def test_draft_respects_the_kill_switch(repo, client):
    llm = ScriptedLLM([_ok_reply()])
    c = _with_llm(client, repo, llm)
    _draft_settings(c, agent_enabled=False)
    r = c.post("/api/v1/mandates/draft", json={"instruction": "tenggiri 50 kg"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "DRAFT_UNAVAILABLE"
    assert llm.seen == []  # the model was never called


def test_drafts_are_rate_limited_per_buyer(repo, client):
    c = _with_llm(client, repo, ScriptedLLM([_ok_reply() for _ in range(4)]))
    _draft_settings(c, agent_draft_rate_per_buyer=2, agent_draft_rate_window_seconds=600)
    assert [c.post("/api/v1/mandates/draft", json={"instruction": "tenggiri 50 kg"}).status_code
            for _ in range(2)] == [200, 200]
    r = c.post("/api/v1/mandates/draft", json={"instruction": "tenggiri 50 kg"})
    assert r.status_code == 429 and r.json()["detail"]["code"] == "DRAFT_RATE_LIMITED"
    assert 0 < int(r.headers["Retry-After"]) <= 600
    # Another buyer has their own allowance.
    from evals.tests.unit.test_agent_approval import SessionUser
    other = client(SessionUser(id="buyer_sari", role="buyer", name="Sari", username="sari"))
    other.app.state.deps.agent_llm = c.app.state.deps.agent_llm
    assert other.post("/api/v1/mandates/draft", json={"instruction": "tenggiri 50 kg"}).status_code == 200


def test_drafts_beyond_the_concurrency_cap_are_turned_away_at_once(repo, client):
    import threading

    started, release = threading.Event(), threading.Event()

    class SlowLLM(ScriptedLLM):
        def invoke(self, messages, **kwargs):
            started.set()
            release.wait(10)
            return super().invoke(messages, **kwargs)

    c = _with_llm(client, repo, SlowLLM([_ok_reply(), _ok_reply()]))
    _draft_settings(c, agent_draft_concurrency=1)
    first = {}
    worker = threading.Thread(target=lambda: first.update(
        r=c.post("/api/v1/mandates/draft", json={"instruction": "tenggiri 50 kg"})))
    worker.start()
    assert started.wait(10)
    try:
        r = c.post("/api/v1/mandates/draft", json={"instruction": "tenggiri 50 kg"})
        assert r.status_code == 429 and r.json()["detail"]["code"] == "DRAFT_BUSY"
    finally:
        release.set()
        worker.join(10)
    assert first["r"].status_code == 200
    # The slot is free again, and the refused request did not use the buyer's allowance.
    assert c.post("/api/v1/mandates/draft", json={"instruction": "tenggiri 50 kg"}).status_code == 200
