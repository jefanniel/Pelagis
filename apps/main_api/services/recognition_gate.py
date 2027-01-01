"""One recognition at a time, and a short line for it.

The CV service handles one photo at a time (docs/deploy.md, "Memory"), so photos
sent together wait their turn. They wait here, in their own worker threads, so
that the CV timeout covers one photo and not the line in front of it, and so that
a full line is refused at once instead of timing out. In-process state: the API
runs one process (docs/deploy.md).
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

from apps.main_api.errors import RecognitionBusy


class RecognitionGate:
    def __init__(self, max_waiting: int, max_wait_seconds: float):
        self._places = threading.BoundedSemaphore(max_waiting + 1)  # the waiting ones and the one in progress
        self._turn = threading.Lock()
        self._max_wait = max_wait_seconds

    @contextmanager
    def turn(self) -> Iterator[None]:
        """Blocks the calling thread until it is this photo's turn. RecognitionBusy
        when the line is full, or when the turn does not come in time."""
        if not self._places.acquire(blocking=False):
            raise RecognitionBusy()
        try:
            if not self._turn.acquire(timeout=self._max_wait):
                raise RecognitionBusy()
            try:
                yield
            finally:
                self._turn.release()
        finally:
            self._places.release()
