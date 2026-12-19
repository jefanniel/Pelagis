"""The agent worker: polls the outbox and runs one turn per mandate with news.

Each tick:
1. expires pending proposals past their auction end, and mandates past their deadline;
2. leases every unprocessed event of a few mandates (one short transaction,
   plan decision 3), never a mandate that already has an event leased;
3. per mandate, runs ONE turn for its whole backlog: the newest event drives
   the gate (freshness), the older ones go into the turn's context. A burst of
   three `new_lot` events costs one turn, not three;
4. marks the events processed. When the gate reports another run in progress
   the lease is released instead, so the events are not lost. When the run
   failed (a model outage, a timeout) the events are kept and retried after a
   backoff; the last attempt's failure is told to the buyer, then they are
   processed.

A tick that crashes leaves its leases to expire; the event is retried, and set
aside after three attempts. Several API processes can each run a worker: the
lease, SKIP LOCKED and the one-running-run index keep a mandate to one turn at
a time.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from apps.main_api.agent.push import PushSender, notify_after_run
from apps.main_api.agent.runner import LLMFactory, RunOutcome, run_event

logger = logging.getLogger(__name__)
LEASE_MARGIN_SECONDS = 60
MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = (60, 180)  # after the first and the second failed attempt
RUN_FAILED_MESSAGE = ("Agen belum bisa bekerja: layanan modelnya gagal dihubungi beberapa kali. "
                      "Jeda lalu lanjutkan mandat untuk mencoba lagi, atau cek lot secara manual.")


@dataclass
class TickReport:
    expired_proposals: int = 0
    expired_mandates: list[str] = field(default_factory=list)
    outcomes: list[RunOutcome] = field(default_factory=list)
    released: int = 0
    retried: int = 0
    crashed: int = 0
    pushes: int = 0


def tick(repo, settings, llm_factory: LLMFactory,
         now: Callable[[], datetime] = lambda: datetime.now(timezone.utc), *, max_mandates: int = 4,
         sender: PushSender | None = None) -> TickReport:
    report = TickReport()
    report.expired_proposals = repo.expire_proposals(now())
    report.expired_mandates = repo.expire_mandates(now())
    lease = float(getattr(settings, "agent_run_timeout_seconds", 300)) + LEASE_MARGIN_SECONDS
    for events in repo.claim_events(now(), lease, max_mandates=max_mandates, max_attempts=MAX_ATTEMPTS):
        newest, earlier = events[-1], tuple(events[:-1])
        ids = [e.id for e in events]
        attempt = max(e.attempts for e in events)
        last_attempt = attempt >= MAX_ATTEMPTS
        try:
            outcome = run_event(repo, settings, newest, llm_factory, now, earlier=earlier,
                                failed_message=RUN_FAILED_MESSAGE if last_attempt else None)
        except Exception:
            # A bug or a database outage outside the run's own error handling.
            # The lease expires and the events are retried, up to MAX_ATTEMPTS.
            logger.exception("agent worker: mandate %s, events %s", newest.mandate_id, ids)
            report.crashed += 1
            continue
        if outcome.gate_failed == "single_run":
            repo.release_events(ids)
            report.released += 1
        elif outcome.status == "failed" and not last_attempt:
            backoff = RETRY_BACKOFF_SECONDS[min(attempt, len(RETRY_BACKOFF_SECONDS)) - 1]
            repo.retry_events(ids, now() + timedelta(seconds=backoff), lease)
            report.retried += 1
        else:
            repo.finish_events(ids, now())
        report.outcomes.append(outcome)
        if sender is not None:
            try:
                report.pushes += notify_after_run(repo, sender, outcome, repo.get_mandate(newest.mandate_id), now())
            except Exception:  # a push problem never undoes a processed run
                logger.warning("agent worker: push after run %s failed", outcome.run_id, exc_info=True)
    return report


class AgentWorker:
    """A daemon thread calling `tick` every `agent_poll_seconds`."""

    def __init__(self, repo, settings, llm_factory: LLMFactory, sender: PushSender | None = None):
        self._repo, self._settings, self._factory, self._sender = repo, settings, llm_factory, sender
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="pelagis-agent-worker", daemon=True)
        self._thread.start()
        logger.info("agent worker started (every %ss)", self._settings.agent_poll_seconds)

    def stop(self, timeout: float = 10) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def _loop(self) -> None:
        interval = float(self._settings.agent_poll_seconds)
        while not self._stop.is_set():
            try:
                report = tick(self._repo, self._settings, self._factory, sender=self._sender)
                for outcome in report.outcomes:
                    logger.info("agent run %s: %s %s", outcome.run_id, outcome.status,
                                outcome.terminal_action or outcome.gate_failed or "")
            except Exception:
                logger.exception("agent worker tick failed")
            self._stop.wait(interval)
