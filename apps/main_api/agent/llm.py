"""The chat models: an OpenAI-compatible gateway (default), OpenCode Go or Gemini, chosen by env.

The runner sees one LangChain chat-model interface (bind_tools, invoke,
tool_calls, usage_metadata) whatever the provider:

- openai_compatible: ChatOpenAI on any OpenAI-compatible chat completions
  endpoint. Endpoint, key and model come only from env (PELAGIS_LLM_BASE_URL,
  PELAGIS_LLM_API_KEY, PELAGIS_LLM_MODEL); there is no built-in default, so
  nothing names a vendor. Pelagis runs DeepSeek this way. With a
  GEMINI_API_KEY, a call that still times out, gets a 5xx or a 429 after the
  client's retries is sent once to Gemini (services/llm_fallback.py).
- opencode_go: ChatOpenAI, on the Responses API (default) or chat completions.
- gemini: ChatGoogleGenerativeAI from langchain-google-genai (default,
  `pip install -e .[gemini]`). Gemini's OpenAI-compatible endpoint answers
  the first tool call, but rejects the follow-up with 400 "Function call is
  missing a thought_signature": ChatOpenAI does not send back the signature
  Gemini 3+ attaches to each tool call. Google's own SDK does. Chat
  completions stays selectable for when that changes; the Responses API is
  refused, as the endpoint answers it 404 (smoke test, 2026-12-19).

    PELAGIS_AGENT_PROVIDER    openai_compatible (default) | opencode_go | gemini
    PELAGIS_AGENT_MODEL       overrides the selected provider's model
    PELAGIS_AGENT_TRANSPORT   responses | chat_completions | google_genai (default per provider)
    PELAGIS_AGENT_REASONING_EFFORT
    PELAGIS_LLM_BASE_URL, PELAGIS_LLM_API_KEY, PELAGIS_LLM_MODEL  for openai_compatible
    OPENCODE_GO_API_KEY, PELAGIS_OPENCODE_GO_MODEL     for opencode_go
    GEMINI_API_KEY, PELAGIS_GEMINI_MODEL               for gemini

Knowledge cards use make_card_llm: the gateway by default, OpenCode Go with
PELAGIS_CARD_PROVIDER=opencode_go.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace

PROVIDERS = ("openai_compatible", "opencode_go", "gemini")
DEFAULT_TRANSPORT = {"openai_compatible": "chat_completions", "opencode_go": "responses", "gemini": "google_genai"}
TRANSPORTS = {"openai_compatible": ("chat_completions",), "opencode_go": ("responses", "chat_completions"),
              "gemini": ("google_genai", "chat_completions")}
# Each client's own retries; a 429 or 5xx that outlasts them fails the run.
# langchain-google-genai defaults to 6, long enough to stall a run for minutes.
MAX_RETRIES = 2
KEY_ENV = {"openai_compatible": "PELAGIS_LLM_API_KEY", "opencode_go": "OPENCODE_GO_API_KEY", "gemini": "GEMINI_API_KEY"}
MODEL_ENV = {"openai_compatible": "PELAGIS_LLM_MODEL", "opencode_go": "PELAGIS_OPENCODE_GO_MODEL",
             "gemini": "PELAGIS_GEMINI_MODEL"}
USER_AGENT = "pelagis-agent/0.1"
CARD_USER_AGENT = "pelagis-knowledge-cards/0.1"
# A card call on Gemini: one writer or verifier reply, p50 about 19 s in the card eval.
CARD_GEMINI_TIMEOUT_SECONDS = 60.0


class AgentLLMUnavailable(Exception):
    """The selected provider cannot be built: no key, or no model named."""


@dataclass(frozen=True)
class AgentLLMConfig:
    provider: str
    model: str
    base_url: str
    transport: str  # responses | chat_completions | google_genai
    reasoning_effort: str | None
    timeout: float
    max_completion_tokens: int | None = None

    def describe(self) -> dict:
        """For agent_runs.model and logs. Never includes the key."""
        return {"provider": self.provider, "model": self.model, "transport": self.transport,
                "reasoning_effort": self.reasoning_effort}


def resolve_config(settings, provider: str | None = None, transport: str | None = None) -> AgentLLMConfig:
    """The agent model's settings for `provider` (default: PELAGIS_AGENT_PROVIDER).

    PELAGIS_AGENT_MODEL and PELAGIS_AGENT_REASONING_EFFORT apply only to the
    selected provider, so testing the other one (the smoke test does) uses
    that provider's own model setting."""
    selected = settings.agent_provider
    provider = provider or selected
    if provider not in PROVIDERS:
        raise AgentLLMUnavailable(f"unknown agent provider {provider!r}; expected one of {PROVIDERS}")
    overrides = provider == selected
    max_completion_tokens: int | None = None
    if provider == "openai_compatible":
        model = (overrides and settings.agent_model) or (settings.llm_model or "").strip()
        effort = (overrides and settings.agent_reasoning_effort) or None
        base_url = settings.llm_base_url.strip()
        timeout = settings.llm_timeout_seconds
        max_completion_tokens = getattr(settings, "llm_max_completion_tokens", None)
        if not base_url:
            raise AgentLLMUnavailable("no gateway endpoint: set PELAGIS_LLM_BASE_URL")
    elif provider == "opencode_go":
        model = (overrides and settings.agent_model) or settings.opencode_go_model
        effort = (overrides and settings.agent_reasoning_effort) or settings.opencode_go_reasoning_effort
        base_url = settings.opencode_go_base_url
        timeout = settings.opencode_go_timeout_seconds
    else:
        model = (overrides and settings.agent_model) or settings.gemini_model
        effort = (overrides and settings.agent_reasoning_effort) or None
        base_url = settings.gemini_base_url
        timeout = settings.opencode_go_timeout_seconds
    if not model:
        raise AgentLLMUnavailable(f"no model for {provider}: set {MODEL_ENV[provider]} or PELAGIS_AGENT_MODEL")
    transport = transport or (overrides and settings.agent_transport) or DEFAULT_TRANSPORT[provider]
    if transport not in TRANSPORTS[provider]:
        raise AgentLLMUnavailable(
            f"{provider} cannot use transport {transport!r}; expected one of {TRANSPORTS[provider]}")
    return AgentLLMConfig(provider=provider, model=model, base_url=base_url, transport=transport,
                          reasoning_effort=effort or None, timeout=timeout,
                          max_completion_tokens=max_completion_tokens)


def api_key(settings, provider: str) -> str:
    """The provider's key, or "" when it is not set (settings stubs included)."""
    field = {"openai_compatible": "llm_api_key", "opencode_go": "opencode_go_api_key", "gemini": "gemini_api_key"}[provider]
    secret = getattr(settings, field, None)
    return secret.get_secret_value().strip() if secret is not None else ""


def make_agent_llm(settings, *, provider: str | None = None, transport: str | None = None,
                   session_id: str | None = None, fallback: bool = True):
    """A LangChain chat model for the agent and mandate drafts. Raises
    AgentLLMUnavailable without a key, a model, or (for google_genai) the
    package. The gateway comes wrapped with the Gemini fallback when there is one."""
    config = resolve_config(settings, provider, transport)
    if config.provider == "openai_compatible":
        return _gateway(settings, config, session_id, USER_AGENT, transport="google_genai" if fallback else None)
    return _build(settings, config, session_id, USER_AGENT)


def make_card_llm(settings, session_id: str | None, *, publishing: bool = False):
    """The chat model one knowledge card runs on (writer and claim verifier):
    PELAGIS_CARD_PROVIDER, Gemini by default. None when that provider has no key.

    `publishing`: the card made on the spot while a lot is published. Each call
    gets PELAGIS_CARD_PUBLISH_TIMEOUT_SECONDS and no retries, so a slow model
    means the reference-notes card, not a hanging publish. The background card
    job keeps the normal timeout and retries."""
    provider = getattr(settings, "card_provider", "gemini")
    timeout = float(getattr(settings, "card_publish_timeout_seconds", 20)) if publishing else None
    retries = 0 if publishing else MAX_RETRIES
    if provider == "gemini":
        if not api_key(settings, "gemini"):
            return None
        # Gemini's OpenAI-compatible endpoint: cards send plain text and read JSON back.
        gemini = AgentLLMConfig(provider="gemini", model=settings.card_gemini_model, base_url=settings.gemini_base_url,
                                transport="chat_completions", reasoning_effort=None,
                                timeout=timeout or CARD_GEMINI_TIMEOUT_SECONDS)
        return _build(settings, gemini, session_id, CARD_USER_AGENT, max_retries=retries)
    if provider == "opencode_go":
        if not api_key(settings, "opencode_go"):
            return None
        from apps.main_api.services.generation import make_opencode_go_llm

        return make_opencode_go_llm(settings, session_id=session_id)
    if not api_key(settings, "openai_compatible"):
        return None
    config = resolve_config(settings, "openai_compatible")
    if timeout is not None:
        config = replace(config, timeout=timeout)
    # Cards send plain text and read JSON back, so Gemini's OpenAI-compatible
    # endpoint serves them (the card eval ran on it); tool calls need its SDK.
    return _gateway(settings, config, session_id, CARD_USER_AGENT, transport="chat_completions", retries=retries)


def _gateway(settings, config: AgentLLMConfig, session_id: str | None, user_agent: str, *, transport: str | None,
             retries: int = MAX_RETRIES):
    """The gateway client, one call at a time per process (llm_max_concurrency).

    With Gemini (`transport` set, PELAGIS_LLM_FALLBACK on, GEMINI_API_KEY set): a
    FallbackChat that retries the gateway itself and sends Gemini what the gateway
    cannot serve, including a call that finds it busy or waits in its queue past
    PELAGIS_LLM_TIMEOUT_SECONDS (queue_timeout). Without: the gateway alone,
    and a busy gateway is waited for."""
    from apps.main_api.services.llm_fallback import FallbackChat, GatedChat, gateway_gate

    gate = gateway_gate(config.base_url, int(getattr(settings, "llm_max_concurrency", 1) or 0))
    backup = None
    if transport and getattr(settings, "llm_fallback", True) and api_key(settings, "gemini"):
        model = settings.fallback_gemini_model
        gemini = AgentLLMConfig(provider="gemini", model=model, base_url=settings.gemini_base_url,
                                transport=transport, reasoning_effort=None, timeout=config.timeout)
        try:
            backup = _build(settings, gemini, None, user_agent, max_retries=0)  # one call, no retries
        except AgentLLMUnavailable:
            backup = None  # no langchain-google-genai: the gateway alone, as without a key
    if backup is None:
        llm = _build(settings, config, session_id, user_agent, max_retries=retries)
        if gate is None:
            return llm
        return GatedChat(llm, gate, timeout=float(getattr(settings, "agent_run_timeout_seconds", 300)))
    llm = _build(settings, config, session_id, user_agent, max_retries=0)
    return FallbackChat(llm, backup, {"provider": config.provider, "model": config.model},
                        {"provider": "gemini", "model": settings.fallback_gemini_model},
                        retries=retries, gate=gate, timeout_reason="queue_timeout")


def _build(settings, config: AgentLLMConfig, session_id: str | None, user_agent: str,
           max_retries: int = MAX_RETRIES):
    key = api_key(settings, config.provider)
    if not key:
        raise AgentLLMUnavailable(f"{KEY_ENV[config.provider]} is not set")
    if config.transport == "google_genai":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:
            raise AgentLLMUnavailable(
                "langchain-google-genai is not installed: pip install -e .[gemini]") from exc
        return ChatGoogleGenerativeAI(
            model=config.model, google_api_key=key, timeout=config.timeout, max_retries=max_retries,
            additional_headers={"User-Agent": user_agent},
            **({"reasoning_effort": config.reasoning_effort} if config.reasoning_effort else {}),
        )
    from langchain_openai import ChatOpenAI

    kwargs: dict = {}
    if config.max_completion_tokens is not None:
        kwargs["max_completion_tokens"] = config.max_completion_tokens
    if config.reasoning_effort:
        if config.transport == "responses":
            kwargs["reasoning"] = {"effort": config.reasoning_effort}
        else:
            kwargs["reasoning_effort"] = config.reasoning_effort
    headers = {"User-Agent": user_agent}
    if config.provider == "opencode_go":
        # OpenCode Go refuses requests without a session header (400 MissingSessionID).
        headers["x-opencode-session"] = session_id or f"pelagis-agent-{uuid.uuid4().hex}"
    return ChatOpenAI(
        model=config.model, base_url=config.base_url, api_key=key, timeout=config.timeout,
        max_retries=max_retries, use_responses_api=config.transport == "responses",
        default_headers=headers, **kwargs,
    )
