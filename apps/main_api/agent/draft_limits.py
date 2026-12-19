"""Limits on mandate drafts (review finding 9).

A draft is one blocking model call inside a request thread, which can take
minutes when the provider is slow. Without a cap, a burst of drafts holds every
thread of the API's pool and approvals and bids wait behind them. So:

- at most `concurrency` drafts run at once across the process; one over that
  is refused straight away (DraftBusy) rather than queued;
- each buyer gets `per_buyer` drafts per `window_seconds` (DraftRateLimited).

A request refused as busy does not use the buyer's allowance. In-process
state: the API runs one process (docs/deploy.md).
"""

from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from typing import Callable, Iterator


class DraftBusy(Exception):
    pass


class DraftRateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__(f"retry after {retry_after}s")
        self.retry_after = retry_after


class DraftLimiter:
    def __init__(self, concurrency: int, per_buyer: int, window_seconds: float,
                 clock: Callable[[], float] = time.monotonic):
        self._slots = threading.BoundedSemaphore(concurrency)
        self._per_buyer = per_buyer
        self._window = window_seconds
        self._clock = clock
        self._recent: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self.key = (concurrency, per_buyer, window_seconds)

    @contextmanager
    def slot(self, buyer_id: str) -> Iterator[None]:
        if not self._slots.acquire(blocking=False):
            raise DraftBusy()
        try:
            with self._lock:
                now = self._clock()
                recent = self._recent[buyer_id]
                while recent and recent[0] <= now - self._window:
                    recent.popleft()
                if len(recent) >= self._per_buyer:
                    raise DraftRateLimited(max(1, math.ceil(recent[0] + self._window - now)))
                recent.append(now)
            yield
        finally:
            self._slots.release()
