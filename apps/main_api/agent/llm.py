"""The agent's chat model, on OpenCode Go (default) or Gemini, chosen by env.

The runner sees one LangChain chat-model interface (bind_tools, invoke,
tool_calls, usage_metadata) whatever the provider:

- opencode_go: ChatOpenAI, on the Responses API (default) or chat completions.
- gemini: ChatGoogleGenerativeAI from langchain-google-genai (default,
  `pip install -e .[gemini]`). Gemini's OpenAI-compatible endpoint answers
  the first tool call, but rejects the follow-up with 400 "Function call is
  missing a thought_signature": ChatOpenAI does not send back the signature
  Gemini 3+ attaches to each tool call. Google's own SDK does. Chat
  completions stays selectable for when that changes; the Responses API is
  refused, as the endpoint answers it 404 (smoke test, 2026-12-19).

    PELAGIS_AGENT_PROVIDER    opencode_go (default) | gemini
    PELAGIS_AGENT_MODEL       overrides the selected provider's model
    PELAGIS_AGENT_TRANSPORT   responses | chat_completions | google_genai (default per provider)
    PELAGIS_AGENT_REASONING_EFFORT
    OPENCODE_GO_API_KEY, PELAGIS_OPENCODE_GO_MODEL     for opencode_go
    GEMINI_API_KEY, PELAGIS_GEMINI_MODEL               for gemini

Knowledge cards never come through here; they stay on OpenCode Go
(services/generation.py).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

PROVIDERS = ("opencode_go", "gemini")
DEFAULT_TRANSPORT = {"opencode_go": "responses", "gemini": "google_genai"}
TRANSPORTS = {"opencode_go": ("responses", "chat_completions"), "gemini": ("google_genai", "chat_completions")}
# Each client's own retries; a 429 or 5xx that outlasts them fails the run.
# langchain-google-genai defaults to 6, long enough to stall a run for minutes.
MAX_RETRIES = 2
KEY_ENV = {"opencode_go": "OPENCODE_GO_API_KEY", "gemini": "GEMINI_API_KEY"}
MODEL_ENV = {"opencode_go": "PELAGIS_OPENCODE_GO_MODEL", "gemini": "PELAGIS_GEMINI_MODEL"}
USER_AGENT = "pelagis-agent/0.1"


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
    if provider == "opencode_go":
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
                          reasoning_effort=effort or None, timeout=timeout)


def api_key(settings, provider: str) -> str:
    secret = settings.opencode_go_api_key if provider == "opencode_go" else settings.gemini_api_key
    return secret.get_secret_value().strip()


def make_agent_llm(settings, *, provider: str | None = None, transport: str | None = None,
                   session_id: str | None = None):
    """A LangChain chat model for the agent. Raises AgentLLMUnavailable without
    a key, a model, or (for google_genai) the package."""
    config = resolve_config(settings, provider, transport)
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
            model=config.model, google_api_key=key, timeout=config.timeout, max_retries=MAX_RETRIES,
            additional_headers={"User-Agent": USER_AGENT},
            **({"reasoning_effort": config.reasoning_effort} if config.reasoning_effort else {}),
        )
    from langchain_openai import ChatOpenAI

    kwargs: dict = {}
    if config.reasoning_effort:
        if config.transport == "responses":
            kwargs["reasoning"] = {"effort": config.reasoning_effort}
        else:
            kwargs["reasoning_effort"] = config.reasoning_effort
    headers = {"User-Agent": USER_AGENT}
    if config.provider == "opencode_go":
        # OpenCode Go refuses requests without a session header (400 MissingSessionID).
        headers["x-opencode-session"] = session_id or f"pelagis-agent-{uuid.uuid4().hex}"
    return ChatOpenAI(
        model=config.model, base_url=config.base_url, api_key=key, timeout=config.timeout,
        max_retries=MAX_RETRIES, use_responses_api=config.transport == "responses",
        default_headers=headers, **kwargs,
    )
