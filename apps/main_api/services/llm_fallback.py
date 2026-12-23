"""Hand a failed model call to a second provider, once.

The OpenAI-compatible gateway (DeepSeek) serves every call. When a call still fails after the
client's own retries with a timeout, a 5xx or a 429, the same call goes to
Gemini once. Anything else (a 400, a bad tool schema, a refused connection)
is not the kind of failure another provider fixes, so it is raised as before.

Each reply carries which provider served it in `response_metadata[SERVED_KEY]`;
the agent runner writes that into the model_call step (Jejak Agen).
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

SERVED_KEY = "pelagis_served_by"

_TIMEOUT_ERRORS = frozenset({"APITimeoutError", "TimeoutException", "ReadTimeout", "ConnectTimeout",
                             "WriteTimeout", "PoolTimeout", "TimeoutError", "DeadlineExceeded"})


def fallback_reason(exc: BaseException) -> str | None:
    """timeout | server_error | rate_limited, or None for a failure to raise as is."""
    if any(cls.__name__ in _TIMEOUT_ERRORS for cls in type(exc).__mro__):
        return "timeout"
    for code in (getattr(exc, "status_code", None), getattr(getattr(exc, "response", None), "status_code", None),
                 getattr(exc, "code", None)):
        if isinstance(code, int) and 100 <= code <= 599:
            if code in (408, 504):
                return "timeout"
            if code == 429:
                return "rate_limited"
            return "server_error" if code >= 500 else None
    return None


def _short(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc)[:300]}"


class FallbackChat:
    """A chat model: `primary` for every call, `fallback` once for a call it failed."""

    def __init__(self, primary, fallback, primary_info: dict, fallback_info: dict, served: list | None = None):
        self.primary, self.fallback = primary, fallback
        self.primary_info, self.fallback_info = dict(primary_info), dict(fallback_info)
        # The card cache key and the card trace name the model by this.
        self.model_name = self.primary_info["model"]
        # Who served each call so far, shared with the bound copies (card trace).
        self.served = served if served is not None else []

    def bind_tools(self, tools, **kwargs) -> FallbackChat:
        return FallbackChat(self.primary.bind_tools(tools, **kwargs), self.fallback.bind_tools(tools, **kwargs),
                            self.primary_info, self.fallback_info, self.served)

    def invoke(self, input, *args, **kwargs):
        try:
            reply = self.primary.invoke(input, *args, **kwargs)
            served = dict(self.primary_info)
        except Exception as exc:
            reason = fallback_reason(exc)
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
