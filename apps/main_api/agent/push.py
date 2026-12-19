"""Web push to the buyer (spec section 9).

After a run, the worker tells the buyer when something needs them:
- new proposals: how many wait, their total in rupiah, and the shortest time
  left, over the buyer's whole queue. Tapping opens the approval queue.
- ask_user, escalate, forced_escalate: the agent's message. Tapping opens the mandate.

Sending is best effort and never fails a run. Without VAPID keys push is off;
the queue still shows through the badge in the app. A subscription the push
service reports gone (404/410) is deleted.

The server makes these requests to URLs a browser handed it, so (review
finding 8): only the browsers' own push services are accepted
(`allowed_endpoint`), a host that resolves to a private address is refused,
redirects are never followed, a buyer keeps at most
MAX_SUBSCRIPTIONS_PER_BUYER devices, and the sending happens on its own
threads (`BackgroundPush`) so a slow push service never holds the agent worker.

The notification text is buyer-facing, so it is Indonesian.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
import threading
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Callable, Protocol
from urllib.parse import urlsplit

from apps.main_api.agent.approval import rupiah

logger = logging.getLogger(__name__)

QUEUE_URL = "/agent/approvals"
QUEUE_TAG = "pelagis-approvals"  # one queue notification at a time; a newer one replaces it
DEFAULT_SUBJECT = "mailto:admin@pelagis.invalid"
NEEDS_BUYER = ("ask_user", "escalate", "forced_escalate")
MAX_SUBSCRIPTIONS_PER_BUYER = 5

# The push services browsers subscribe to: Chrome, Edge-on-Android, Opera,
# Samsung Internet (FCM); Safari (Apple); Firefox (Mozilla); Edge on Windows (WNS).
# A host matches itself or any subdomain.
PUSH_HOSTS = ("fcm.googleapis.com", "push.apple.com", "push.services.mozilla.com", "notify.windows.com")


def allowed_endpoint(endpoint: str) -> bool:
    """HTTPS on the default port to a known push service, with no credentials in the URL."""
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or parts.username is not None or parts.password is not None:
        return False
    if port not in (None, 443):
        return False
    return any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    return ip.is_global and not ip.is_multicast


def _resolve(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)]


@dataclass(frozen=True)
class Subscription:
    buyer_id: str
    endpoint: str
    keys: dict


class PushSender(Protocol):
    def send(self, subscription: Subscription, payload: dict) -> str:
        """`sent`, `gone` (delete the subscription) or `failed`."""


def _minutes(delta_seconds: float) -> str:
    minutes = max(0, int(delta_seconds // 60))
    if minutes < 60:
        return f"{minutes} menit"
    hours, rest = divmod(minutes, 60)
    return f"{hours} jam" if not rest else f"{hours} jam {rest} menit"


def queue_notification(pending: list, now: datetime) -> dict | None:
    """The queue summary: count, total rupiah, soonest end. None when the queue is empty."""
    bids = [p for p in pending if p.status == "pending"]
    if not bids:
        return None
    total = sum((p.total or Decimal(0)) for p in bids)
    ends = [p.expires_at for p in bids if p.expires_at is not None]
    body = f"Total {rupiah(total)}" if total else "Usulan spesies pengganti"
    if ends:
        body += f" · tercepat selesai {_minutes((min(ends) - now).total_seconds())} lagi"
    return {"title": f"{len(bids)} usulan menunggu persetujuan Anda", "body": body,
            "url": QUEUE_URL, "tag": QUEUE_TAG}


def attention_notification(mandate_id: str, message: str) -> dict:
    return {"title": "Agen butuh keputusan Anda", "body": message[:160],
            "url": f"/agent/{mandate_id}", "tag": f"pelagis-mandate-{mandate_id}"}


def notify_after_run(repo, sender: PushSender | None, outcome, mandate, now: datetime) -> int:
    """Push what the run produced for the buyer. Returns how many pushes were sent."""
    if sender is None or outcome.status not in ("completed", "failed"):
        return 0
    if outcome.status == "failed":
        # Only the last failed attempt carries a message; earlier ones are retried quietly.
        if not outcome.message_to_user:
            return 0
        payload = attention_notification(mandate.id, outcome.message_to_user)
    elif outcome.proposal_ids:
        payload = queue_notification(repo.buyer_proposals(mandate.buyer_id, status="pending"), now)
    elif outcome.terminal_action in NEEDS_BUYER and outcome.message_to_user:
        payload = attention_notification(mandate.id, outcome.message_to_user)
    else:
        return 0
    if payload is None:
        return 0
    sent = 0
    for subscription in repo.push_subscriptions(mandate.buyer_id):
        result = sender.send(subscription, payload)
        if result == "gone":
            repo.delete_push_subscription(subscription.buyer_id, subscription.endpoint)
        sent += result in ("sent", "queued")
    return sent


class BackgroundPush:
    """Hands each send to a small thread pool and returns `queued` at once, so
    a push service that is slow or never answers (10 s timeout each) cannot
    hold the agent worker. A gone subscription is deleted from the pool thread.
    Past `max_pending` queued sends, new ones are dropped with a warning."""

    def __init__(self, sender: PushSender, repo, *, workers: int = 2, max_pending: int = 200):
        self._sender, self._repo = sender, repo
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="pelagis-push")
        self._pending: set[Future] = set()
        self._max_pending = max_pending
        self._lock = threading.Lock()

    def send(self, subscription: Subscription, payload: dict) -> str:
        with self._lock:
            if len(self._pending) >= self._max_pending:
                logger.warning("web push queue full; dropping a notification")
                return "failed"
            future = self._pool.submit(self._deliver, subscription, payload)
            self._pending.add(future)
        future.add_done_callback(self._done)
        return "queued"

    def _deliver(self, subscription: Subscription, payload: dict) -> None:
        try:
            if self._sender.send(subscription, payload) == "gone":
                self._repo.delete_push_subscription(subscription.buyer_id, subscription.endpoint)
        except Exception:
            logger.warning("web push failed", exc_info=True)

    def _done(self, future: Future) -> None:
        with self._lock:
            self._pending.discard(future)

    def drain(self, timeout: float | None = None) -> None:
        """Wait for what is queued now (tests, shutdown)."""
        with self._lock:
            pending = set(self._pending)
        wait(pending, timeout=timeout)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


class _NoRedirectSession:
    """A requests session whose POST never follows a redirect: a push service
    has no reason to send one, and following it would let a subscription
    reach an address the checks above never saw."""

    def __init__(self):
        import requests

        self._session = requests.Session()

    def post(self, url, **kwargs):
        kwargs["allow_redirects"] = False
        return self._session.post(url, **kwargs)


class WebPushSender:
    """pywebpush with the app's VAPID key. One HTTP request per subscription."""

    def __init__(self, private_key: str, subject: str, *, resolve: Callable[[str], list[str]] = _resolve):
        self._key = private_key
        self._subject = subject or DEFAULT_SUBJECT
        self._resolve = resolve

    def send(self, subscription: Subscription, payload: dict) -> str:
        from pywebpush import WebPushException, webpush

        if not allowed_endpoint(subscription.endpoint):
            return "gone"  # stored before the allowlist, or edited by hand: drop it unsent
        host = urlsplit(subscription.endpoint).hostname or ""
        try:
            if not all(_public(a) for a in self._resolve(host)):
                logger.warning("web push: %s resolves to a non-public address; not sent", host)
                return "failed"
        except (OSError, ValueError):
            logger.warning("web push: cannot resolve %s", host)
            return "failed"
        try:
            webpush(
                requests_session=_NoRedirectSession(),  # type: ignore[arg-type]
                subscription_info={"endpoint": subscription.endpoint, "keys": subscription.keys},
                data=json.dumps(payload, ensure_ascii=False),
                vapid_private_key=self._key,
                vapid_claims={"sub": self._subject},
                ttl=3600,
                timeout=10,
            )
            return "sent"
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):
                return "gone"
            logger.warning("web push failed (%s)", status)
            return "failed"
        except Exception:  # network, bad key: push never breaks a run
            logger.warning("web push failed", exc_info=True)
            return "failed"


def make_sender(settings) -> WebPushSender | None:
    key = settings.vapid_private_key.get_secret_value() if settings is not None else ""
    if not key or not settings.vapid_public_key:
        return None
    return WebPushSender(key, settings.vapid_subject)
