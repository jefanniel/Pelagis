"""Web push and demo mode: the notification texts, who gets pushed when, gone
subscriptions, the real pywebpush encryption with the HTTP call stubbed, the
push and settings endpoints, and the demo bot."""

import base64
import os
from datetime import timedelta
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr

from apps.main_api.agent.push import (
    QUEUE_URL,
    Subscription,
    WebPushSender,
    attention_notification,
    notify_after_run,
    queue_notification,
)
from apps.main_api.agent.runner import RunOutcome
from apps.main_api.agent.worker import tick
from evals.tests.unit.test_agent_approval import DEWI, OTHER, _propose, client, repo  # noqa: F401
from evals.tests.unit.test_agent_core import NOW, SETTINGS
from evals.tests.unit.test_agent_runner import ScriptedLLM, call, factory, reply
from scripts.generate_vapid_keys import generate

pytestmark = pytest.mark.unit


class FakeSender:
    def __init__(self, result="sent"):
        self.sent, self.result = [], result

    def send(self, subscription, payload):
        self.sent.append((subscription.endpoint, payload))
        return self.result


def _subscribe(repo, endpoint="https://push.example/abc"):
    repo.save_push_subscription("buyer_dewi", endpoint, {"p256dh": "x" * 20, "auth": "y" * 16})


def test_queue_notification_has_count_total_and_soonest_end(repo):
    _propose(repo, "a", 70000)   # 20 kg, ends in 3 h
    _propose(repo, "b", 61000)   # 30 kg, ends in 5 h
    payload = queue_notification(repo.buyer_proposals("buyer_dewi", status="pending"), NOW)
    assert payload == {"title": "2 usulan menunggu persetujuan Anda",
                       "body": "Total Rp3.230.000 · tercepat selesai 3 jam lagi",
                       "url": QUEUE_URL, "tag": "pelagis-approvals"}
    assert queue_notification([], NOW) is None


def test_proposals_push_the_queue_to_every_device(repo):
    _subscribe(repo, "https://push.example/phone")
    _subscribe(repo, "https://push.example/laptop")
    pid = _propose(repo, "a", 70000)
    sender = FakeSender()
    outcome = RunOutcome(run_id="r", status="completed", terminal_action="proposed", proposal_ids=[pid])
    assert notify_after_run(repo, sender, outcome, repo.get_mandate("m1"), NOW) == 2
    assert {e for e, _ in sender.sent} == {"https://push.example/phone", "https://push.example/laptop"}


@pytest.mark.parametrize("action,pushed", [("ask_user", True), ("escalate", True), ("forced_escalate", True),
                                           ("wait", False), ("done", False)])
def test_only_turns_that_need_the_buyer_push(repo, action, pushed):
    _subscribe(repo)
    sender = FakeSender()
    outcome = RunOutcome(run_id="r", status="completed", terminal_action=action, message_to_user="Perlu Anda.")
    notify_after_run(repo, sender, outcome, repo.get_mandate("m1"), NOW)
    assert bool(sender.sent) is pushed
    if pushed:
        assert sender.sent[0][1] == attention_notification("m1", "Perlu Anda.")


def test_a_gone_subscription_is_deleted(repo):
    _subscribe(repo)
    pid = _propose(repo, "a", 70000)
    outcome = RunOutcome(run_id="r", status="completed", terminal_action="proposed", proposal_ids=[pid])
    assert notify_after_run(repo, FakeSender("gone"), outcome, repo.get_mandate("m1"), NOW) == 0
    assert repo.push_subscriptions("buyer_dewi") == []


def test_the_worker_pushes_after_a_proposing_run(repo):
    _subscribe(repo)
    repo.add_event("m1", "mandate_approved", created_at=NOW)
    sender = FakeSender()
    llm = ScriptedLLM([
        reply(call("propose_bid", {"lot_id": "a", "price_per_kg": 70000, "reason": "Cocok."})),
        reply(call("finish_turn", {"action": "proposed", "message_to_user": "Ada 1 usulan.",
                                   "wait_reason": "Lot lain di atas median."})),
    ])
    report = tick(repo, SETTINGS, factory(llm), lambda: NOW + timedelta(minutes=1), sender=sender)
    assert report.pushes == 1 and sender.sent[0][1]["title"] == "1 usulan menunggu persetujuan Anda"


def test_web_push_sender_encrypts_and_signs(monkeypatch):
    browser = ec.generate_private_key(ec.SECP256R1())
    p256dh = base64.urlsafe_b64encode(browser.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)).rstrip(b"=").decode()
    auth = base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode()
    seen = {}

    def fake_post(self, url, data=None, headers=None, timeout=None, **kw):
        seen.update(url=url, headers=headers, size=len(data))
        return SimpleNamespace(status_code=seen.get("status", 201), text="", headers={}, reason="Gone")

    import requests
    monkeypatch.setattr(requests.Session, "post", fake_post)
    _, private = generate()
    sender = WebPushSender(private, "", resolve=lambda host: ["142.250.4.95"])
    sub = Subscription("buyer_dewi", "https://fcm.googleapis.com/fcm/send/xyz", {"p256dh": p256dh, "auth": auth})
    assert sender.send(sub, {"title": "1 usulan", "body": "Total Rp1.400.000"}) == "sent"
    assert seen["headers"]["content-encoding"] == "aes128gcm" and seen["size"] > 16
    assert seen["headers"]["Authorization"].startswith("vapid t=")
    seen["status"] = 410
    assert sender.send(sub, {"title": "x"}) == "gone"


# --- endpoints ----------------------------------------------------------------------

def _settings(c, **overrides):
    base = dict(agent_demo_mode=False, demo_data=False, vapid_public_key="", vapid_private_key=SecretStr(""))
    c.app.state.settings = SimpleNamespace(**{**base, **overrides})


def test_push_endpoints(repo, client):
    c = client(DEWI)
    _settings(c)
    assert c.get("/api/v1/agent/settings").json() == {"demo_mode": False, "demo_reset": False, "push_public_key": None}
    assert c.get("/api/v1/push/vapid-public-key").status_code == 404
    _settings(c, vapid_public_key="BPub", vapid_private_key=SecretStr("priv"))
    assert c.get("/api/v1/push/vapid-public-key").json() == {"public_key": "BPub"}
    body = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "p" * 20, "auth": "a" * 16}}
    assert c.post("/api/v1/push-subscriptions", json=body).status_code == 204
    assert c.post("/api/v1/push-subscriptions", json=body).status_code == 204  # idempotent
    assert len(repo.push_subscriptions("buyer_dewi")) == 1
    assert client(OTHER).request("DELETE", "/api/v1/push-subscriptions",
                                 json={"endpoint": body["endpoint"]}).status_code == 204
    assert len(repo.push_subscriptions("buyer_dewi")) == 1  # someone else cannot remove it
    assert c.request("DELETE", "/api/v1/push-subscriptions", json={"endpoint": body["endpoint"]}).status_code == 204
    assert repo.push_subscriptions("buyer_dewi") == []
    assert c.post("/api/v1/push-subscriptions",
                  json={**body, "endpoint": "http://insecure.example/x"}).status_code == 422


class _Lots:
    def __init__(self, repo):
        self.repo = repo

    def place_bid(self, lot_id, buyer_id, amount):
        return self.repo.place_bid(lot_id, buyer_id, amount, NOW)


def test_demo_outbid_is_404_outside_demo_mode(repo, client):
    c = client(DEWI)
    _settings(c)
    assert c.post("/api/v1/demo/outbid/a").status_code == 404


def test_demo_bot_beats_a_pending_proposal_so_approval_fails_its_recheck(repo, client):
    c = client(DEWI)
    _settings(c, agent_demo_mode=True)
    c.app.state.deps.lot_repo = _Lots(repo)
    pid = _propose(repo, "a", 70000)               # highest is 66,000
    bot = c.post("/api/v1/demo/outbid/a").json()
    assert bot["amount_per_kg"] == "71000.00"      # above the proposal, not just the highest bid
    result = c.post(f"/api/v1/bid-proposals/{pid}/approve").json()
    assert result["failure_code"] == "OUTBID" and "71.000" in result["message"]


def test_demo_bot_outbids_a_placed_bid_and_wakes_the_agent(repo, client):
    c = client(DEWI)
    _settings(c, agent_demo_mode=True)
    c.app.state.deps.lot_repo = _Lots(repo)
    pid = _propose(repo, "a", 70000)
    assert c.post(f"/api/v1/bid-proposals/{pid}/approve").json()["result"] == "placed"
    c.post("/api/v1/demo/outbid/a")
    assert [e.type for e in repo.events("m1")][-1] == "outbid"


def test_served_app_reads_cors_origins_from_the_environment(monkeypatch):
    from fastapi.testclient import TestClient
    from apps.main_api.main import create_main_app
    from apps.main_api.ports import AppDependencies

    monkeypatch.setenv("PELAGIS_CORS_ALLOW_ORIGINS", "https://staging.pelagis.example")
    stub = object()
    app = create_main_app(deps=AppDependencies(cv_client=stub, species_repo=stub, prediction_repo=stub,
                                               image_store=stub, embedder=stub))
    preflight = {"Access-Control-Request-Method": "POST"}
    ok = TestClient(app).options("/api/v1/auth/login", headers={"Origin": "https://staging.pelagis.example", **preflight})
    assert ok.status_code == 200
    blocked = TestClient(app).options("/api/v1/auth/login", headers={"Origin": "https://evil.example", **preflight})
    assert blocked.status_code == 400


# --- push hardening (review finding 8) ----------------------------------------------------

FCM = "https://fcm.googleapis.com/fcm/send/"


@pytest.mark.parametrize("endpoint,allowed", [
    (FCM + "abc", True),
    ("https://web.push.apple.com/QGx", True),
    ("https://updates.push.services.mozilla.com/wpush/v2/gAAA", True),
    ("https://wns2-par02p.notify.windows.com/w/?token=x", True),
    ("https://push.example/abc", False),
    ("https://169.254.169.254/latest", False),
    ("https://fcm.googleapis.com.evil.example/x", False),
    ("https://user@fcm.googleapis.com/x", False),
    ("https://fcm.googleapis.com:8443/x", False),
    ("http://fcm.googleapis.com/x", False),
])
def test_only_known_push_services_are_accepted(endpoint, allowed):
    from apps.main_api.agent.push import allowed_endpoint

    assert allowed_endpoint(endpoint) is allowed


def test_subscribing_to_an_unknown_host_is_refused(repo, client):
    c = client(DEWI)
    body = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "p" * 20, "auth": "a" * 16}}
    assert c.post("/api/v1/push-subscriptions", json=body).status_code == 422
    assert repo.push_subscriptions("buyer_dewi") == []


def test_a_buyer_keeps_only_their_newest_subscriptions(repo):
    from apps.main_api.agent.push import MAX_SUBSCRIPTIONS_PER_BUYER

    for i in range(MAX_SUBSCRIPTIONS_PER_BUYER + 3):
        _subscribe(repo, f"{FCM}device{i}")
    kept = {s.endpoint for s in repo.push_subscriptions("buyer_dewi")}
    assert kept == {f"{FCM}device{i}" for i in range(3, MAX_SUBSCRIPTIONS_PER_BUYER + 3)}


def _sub_keys():
    browser = ec.generate_private_key(ec.SECP256R1())
    p256dh = base64.urlsafe_b64encode(browser.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)).rstrip(b"=").decode()
    return {"p256dh": p256dh, "auth": base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode()}


def test_the_sender_never_follows_a_redirect(monkeypatch):
    import requests

    calls = []

    def fake_post(self, url, data=None, headers=None, timeout=None, **kw):
        calls.append(kw)
        return SimpleNamespace(status_code=301, text="", headers={"Location": "http://10.0.0.5/"}, reason="Moved")

    monkeypatch.setattr(requests.Session, "post", fake_post)
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("module-level post follows redirects"))
    _, private = generate()
    sender = WebPushSender(private, "", resolve=lambda host: ["142.250.4.95"])
    assert sender.send(Subscription("buyer_dewi", FCM + "xyz", _sub_keys()), {"title": "x"}) == "failed"
    assert len(calls) == 1 and calls[0].get("allow_redirects") is False


@pytest.mark.parametrize("address", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "::1", "fd00::1"])
def test_the_sender_refuses_a_push_host_that_resolves_to_a_private_address(monkeypatch, address):
    import requests

    monkeypatch.setattr(requests.Session, "post", lambda *a, **k: pytest.fail("must not connect"))
    _, private = generate()
    sender = WebPushSender(private, "", resolve=lambda host: [address])
    assert sender.send(Subscription("buyer_dewi", FCM + "xyz", _sub_keys()), {"title": "x"}) == "failed"


def test_a_stored_subscription_to_an_unknown_host_is_dropped_unsent(monkeypatch):
    import requests

    monkeypatch.setattr(requests.Session, "post", lambda *a, **k: pytest.fail("must not connect"))
    _, private = generate()
    sender = WebPushSender(private, "", resolve=lambda host: ["93.184.216.34"])
    assert sender.send(Subscription("buyer_dewi", "https://push.example/old", _sub_keys()), {"title": "x"}) == "gone"


def test_pushes_are_sent_off_the_worker_thread(repo):
    import threading

    from apps.main_api.agent.push import BackgroundPush

    release, done = threading.Event(), threading.Event()

    class SlowSender:
        def send(self, subscription, payload):
            release.wait(10)
            done.set()
            return "gone"

    _subscribe(repo, FCM + "phone")
    pid = _propose(repo, "a", 70000)
    outcome = RunOutcome(run_id="r", status="completed", terminal_action="proposed", proposal_ids=[pid])
    background = BackgroundPush(SlowSender(), repo, workers=1)
    try:
        assert notify_after_run(repo, background, outcome, repo.get_mandate("m1"), NOW) == 1  # returned while sending
        assert not done.is_set()
        release.set()
        background.drain(10)
        assert done.is_set() and repo.push_subscriptions("buyer_dewi") == []  # gone, deleted in the background
    finally:
        release.set()
        background.close()
