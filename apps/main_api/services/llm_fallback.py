"""Hand a failed model call to a second provider, once.

The OpenAI-compatible gateway (DeepSeek) serves every call. The same call goes
to Gemini once when the gateway:

- times out, returns a 5xx or a 429 after `retries` retries (reason timeout,
  server_error, rate_limited);
- answers 429 "concurrency limit": all of the workspace's slots and its queue
  are taken, so waiting only delays the turn; no retry (concurrency_limit);
- does not answer within the client's per-call timeout. For the gateway this
  is a call stuck in its queue (`timeout_reason="queue_timeout"`): no retry,
  since a retry would only queue again;
- is already serving another call from this process (`gate`): the call goes to
  Gemini without trying the gateway (concurrency_limit);
- replies with no text and no tool call: cut off at its output cap with
  finish_reason "length" (truncated), or simply empty (empty_reply);
- cannot be reached at all: a refused or reset connection, after the retries
  (unreachable).

Anything else (a 400, a bad tool schema) is not the kind of failure another
provider fixes, so it is raised as before.

Each reply carries which provider served it in `response_metadata[SERVED_KEY]`;
the agent runner writes that into the model_call step (Jejak Agen).

Without Gemini, `GatedChat` keeps the gateway to one call at a time in this
process by waiting for the gate, so overlapping turns queue instead of failing.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

logger = logging.getLogger(__name__)

SERVED_KEY = "pelagis_served_by"

_TIMEOUT_ERRORS = frozenset({"APITimeoutError", "TimeoutException", "ReadTimeout", "ConnectTimeout",
                             "WriteTimeout", "PoolTimeout", "TimeoutError", "DeadlineExceeded"})


_UNREACHABLE_ERRORS = frozenset({"APIConnectionError", "ConnectError", "RemoteProtocolError"})


def fallback_reason(exc: BaseException) -> str | None:
    """timeout | unreachable | server_error | rate_limited | concurrency_limit, or None to raise as is."""
    names = {cls.__name__ for cls in type(exc).__mro__}
    if names & _TIMEOUT_ERRORS:
        return "timeout"
    if names & _UNREACHABLE_ERRORS:  # refused, reset or no DNS: the gateway is down, Gemini may not be
        return "unreachable"
    for code in (getattr(exc, "status_code", None), getattr(getattr(exc, "response", None), "status_code", None),
                 getattr(exc, "code", None)):
        if isinstance(code, int) and 100 <= code <= 599:
            if code in (408, 504):
                return "timeout"
            if code == 429:
                return "concurrency_limit" if "concurrency limit" in str(exc).casefold() else "rate_limited"
            return "server_error" if code >= 500 else None
    return None


def _short(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc)[:300]}"


def unusable_reply(reply) -> str | None:
    """truncated | empty_reply for a reply with no text and no tool call, else None."""
    if getattr(reply, "tool_calls", None):
        return None
    content = getattr(reply, "content", None)
    if isinstance(content, list):
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    if isinstance(content, str) and content.strip():
        return None
    metadata = getattr(reply, "response_metadata", None) or {}
    return "truncated" if metadata.get("finish_reason") in ("length", "MAX_TOKENS") else "empty_reply"


class _Unusable(Exception):
    def __init__(self, reason: str, reply):
        super().__init__(f"the reply has no text and no tool call ({reason})")
        self.reason, self.reply = reason, reply


class _Busy(Exception):
    def __str__(self) -> str:
        return "the gateway is serving another call from this process"


_GATES: dict[tuple, threading.BoundedSemaphore] = {}
_GATES_LOCK = threading.Lock()


def gateway_gate(base_url: str | None, slots: int) -> threading.BoundedSemaphore | None:
    """One gate per gateway in this process, shared by agent turns, drafts and cards. None for no limit."""
    if not slots or slots < 1:
        return None
    with _GATES_LOCK:
        return _GATES.setdefault((base_url, slots), threading.BoundedSemaphore(slots))


class GatedChat:
    """A chat model that waits for its gate: one gateway call at a time, the rest queue."""

    def __init__(self, inner, gate, timeout: float = 300):
        self.inner, self.gate, self.timeout = inner, gate, timeout

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def bind_tools(self, tools, **kwargs) -> GatedChat:
        return GatedChat(self.inner.bind_tools(tools, **kwargs), self.gate, self.timeout)

    def invoke(self, input, *args, **kwargs):
        if not self.gate.acquire(timeout=self.timeout):
            raise TimeoutError(f"waited {self.timeout:.0f} s for the gateway")
        try:
            return self.inner.invoke(input, *args, **kwargs)
        finally:
            self.gate.release()


class FallbackChat:
    """A chat model: `primary` for every call, `fallback` once for a call it failed."""

    def __init__(self, primary, fallback, primary_info: dict, fallback_info: dict, served: list | None = None, *,
                 retries: int = 0, sleep: Callable[[float], None] = time.sleep, gate=None,
                 timeout_reason: str = "timeout"):
        self.primary, self.fallback = primary, fallback
        # Retries on the gateway before Gemini, for timeouts, 5xx and plain 429s.
        # The gateway client itself is then built without retries.
        self.retries, self.sleep, self.gate = retries, sleep, gate
        # What a timeout is called; anything but "timeout" also skips the retries.
        self.timeout_reason = timeout_reason
        self.primary_info, self.fallback_info = dict(primary_info), dict(fallback_info)
        # The card cache key and the card trace name the model by this.
        self.model_name = self.primary_info["model"]
        # Who served each call so far, shared with the bound copies (card trace).
        self.served = served if served is not None else []

    def bind_tools(self, tools, **kwargs) -> FallbackChat:
        return FallbackChat(self.primary.bind_tools(tools, **kwargs), self.fallback.bind_tools(tools, **kwargs),
                            self.primary_info, self.fallback_info, self.served, retries=self.retries,
                            sleep=self.sleep, gate=self.gate, timeout_reason=self.timeout_reason)

    def _primary(self, input, *args, **kwargs):
        """The gateway's reply, or the exception to hand to Gemini, with its reason."""
        if self.gate is not None and not self.gate.acquire(blocking=False):
            raise _Busy()
        try:
            for attempt in range(self.retries + 1):
                try:
                    reply = self.primary.invoke(input, *args, **kwargs)
                except Exception as exc:
                    reason = self._reason(exc)
                    if reason in (None, "concurrency_limit", "queue_timeout") or attempt == self.retries:
                        raise
                    self.sleep(min(2.0 ** attempt, 8.0))
                    continue
                if (unusable := unusable_reply(reply)) is not None:
                    raise _Unusable(unusable, reply)
                return reply
        finally:
            if self.gate is not None:
                self.gate.release()

    def _reason(self, exc: BaseException) -> str | None:
        reason = fallback_reason(exc)
        return self.timeout_reason if reason == "timeout" else reason

    def invoke(self, input, *args, **kwargs):
        try:
            reply = self._primary(input, *args, **kwargs)
            served = dict(self.primary_info)
        except Exception as exc:
            reason = (exc.reason if isinstance(exc, _Unusable) else
                      "concurrency_limit" if isinstance(exc, _Busy) else self._reason(exc))
            if reason is None:
                raise
            logger.warning("%s/%s failed (%s), handing the call to %s/%s", self.primary_info["provider"],
                           self.primary_info["model"], reason, self.fallback_info["provider"],
                           self.fallback_info["model"])
            try:
                reply = self.fallback.invoke(input, *args, **kwargs)
            except Exception as second:
                second.pelagis_attempts = [{**self.primary_info, "reason": reason, "error": _short(exc)},
                                           {**self.fallback_info, "error": _short(second)}]
                raise second from exc
            served = {**self.fallback_info,
                      "fallback_from": {**self.primary_info, "reason": reason, "error": _short(exc)}}
        metadata = getattr(reply, "response_metadata", None)
        if isinstance(metadata, dict):
            metadata[SERVED_KEY] = served
        self.served.append(served)
        return reply
