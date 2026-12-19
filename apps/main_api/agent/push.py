"""Web push to the buyer (spec section 9).

After a run, the worker tells the buyer when something needs them:
- new proposals: how many wait, their total in rupiah, and the shortest time
  left, over the buyer's whole queue. Tapping opens the approval queue.
- ask_user, escalate, forced_escalate: the agent's message. Tapping opens the mandate.

Sending is best effort and never fails a run. Without VAPID keys push is off;
the queue still shows through the badge in the app. A subscription the push
service reports gone (404/410) is deleted.

The notification text is buyer-facing, so it is Indonesian.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from apps.main_api.agent.approval import rupiah

logger = logging.getLogger(__name__)

QUEUE_URL = "/agent/approvals"
QUEUE_TAG = "pelagis-approvals"  # one queue notification at a time; a newer one replaces it
DEFAULT_SUBJECT = "mailto:admin@pelagis.invalid"
NEEDS_BUYER = ("ask_user", "escalate", "forced_escalate")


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
        sent += result == "sent"
    return sent


class WebPushSender:
    """pywebpush with the app's VAPID key. One HTTP request per subscription."""

    def __init__(self, private_key: str, subject: str):
        self._key = private_key
        self._subject = subject or DEFAULT_SUBJECT

    def send(self, subscription: Subscription, payload: dict) -> str:
        from pywebpush import WebPushException, webpush

        try:
            webpush(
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
