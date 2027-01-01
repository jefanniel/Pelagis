from datetime import datetime, time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Both spellings, since tools disagree on which they resolve.
DEFAULT_CORS_ALLOW_ORIGINS = (
    "http://localhost:3000,http://127.0.0.1:3000,"
    "http://localhost:3111,http://127.0.0.1:3111"
)


def parse_origins(value: str) -> list[str]:
    """Split a comma-separated origin list. Blank denies every origin."""
    return [origin.strip() for origin in value.split(",") if origin.strip()]


class MainSettings(BaseSettings):
    """Application settings.

    Secrets are typed as SecretStr and only exposed via get_secret_value(),
    so repr()/serialization never leaks them. The OpenCode API key is blank by
    default; it is required only when the production OpenCode client is
    constructed (a later task), not for settings construction or unit tests.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(validation_alias=AliasChoices("PELAGIS_DATABASE_URL", "database_url"))
    cv_service_url: str = Field(default="http://localhost:8001", validation_alias=AliasChoices("PELAGIS_CV_SERVICE_URL", "cv_service_url"))
    cv_timeout_seconds: float = Field(default=30.0, validation_alias=AliasChoices("PELAGIS_CV_TIMEOUT_SECONDS", "cv_timeout_seconds"))
    cv_max_image_bytes: int = Field(default=10 * 1024 * 1024, validation_alias=AliasChoices("PELAGIS_CV_MAX_IMAGE_BYTES", "cv_max_image_bytes"))
    # Photos waiting while one is recognised (services/recognition_gate.py); one over
    # that, or one that waits longer than the limit, gets a "busy" answer. The
    # browser's limit (lib/api/fish.ts) must stay above the wait plus cv_timeout_seconds.
    cv_max_waiting: int = Field(default=2, ge=0, validation_alias=AliasChoices("PELAGIS_CV_MAX_WAITING", "cv_max_waiting"))
    cv_max_wait_seconds: float = Field(default=30.0, gt=0, validation_alias=AliasChoices("PELAGIS_CV_MAX_WAIT_SECONDS", "cv_max_wait_seconds"))
    image_storage_dir: Path = Field(default=Path("data/images"), validation_alias=AliasChoices("PELAGIS_IMAGE_STORAGE_DIR", "image_storage_dir"))
    embedding_model_name: str = Field(default="intfloat/multilingual-e5-base", validation_alias=AliasChoices("PELAGIS_EMBEDDING_MODEL_NAME", "embedding_model_name"))
    embedding_dimension: int = Field(default=768, validation_alias=AliasChoices("PELAGIS_EMBEDDING_DIMENSION", "embedding_dimension"))
    embedding_device: str = Field(default="cpu", validation_alias=AliasChoices("PELAGIS_EMBEDDING_DEVICE", "embedding_device"))
    opencode_go_base_url: str = Field(default="https://opencode.ai/zen/go/v1", validation_alias=AliasChoices("PELAGIS_OPENCODE_GO_BASE_URL", "opencode_go_base_url"))
    # Blank key allowed; the production OpenCode client constructor enforces it.
    opencode_go_api_key: SecretStr = Field(default=SecretStr(""), validation_alias=AliasChoices("OPENCODE_GO_API_KEY", "opencode_go_api_key"))
    opencode_go_model: str = Field(default="gpt-6-luna", validation_alias=AliasChoices("PELAGIS_OPENCODE_GO_MODEL", "opencode_go_model"))
    opencode_go_timeout_seconds: float = Field(default=60.0, validation_alias=AliasChoices("PELAGIS_OPENCODE_GO_TIMEOUT_SECONDS", "opencode_go_timeout_seconds"))
    # Responses-API reasoning effort for every card LLM call (none|low|medium|high|xhigh|max);
    # "low" had the best fact coverage per dollar in the 11-species sweep (evals/results/iteration-3).
    opencode_go_reasoning_effort: str | None = Field(default="low", validation_alias=AliasChoices("PELAGIS_OPENCODE_GO_REASONING_EFFORT", "opencode_go_reasoning_effort"))
    # A plain string: pydantic-settings would JSON-parse a list[str] field.
    cors_allow_origins: str = Field(
        default=DEFAULT_CORS_ALLOW_ORIGINS,
        validation_alias=AliasChoices("PELAGIS_CORS_ALLOW_ORIGINS", "cors_allow_origins"),
    )
    # Blank means a random secret per process (services/session.py): sessions
    # then die on every restart and differ between workers, but nobody can
    # forge one from a value published in the repository.
    session_secret: SecretStr = Field(default=SecretStr(""), validation_alias=AliasChoices("PELAGIS_SESSION_SECRET", "session_secret"))
    # Off by default because local development is plain http, where a Secure
    # cookie is never sent back. Turn it on behind https.
    session_cookie_secure: bool = Field(default=False, validation_alias=AliasChoices("PELAGIS_SESSION_COOKIE_SECURE", "session_cookie_secure"))

    # Buyer procurement agent (docs/agent-plan.md). Off unless switched on:
    # the kill switch is the first pre-model gate check.
    agent_enabled: bool = Field(default=False, validation_alias=AliasChoices("PELAGIS_AGENT_ENABLED", "agent_enabled"))
    agent_worker_enabled: bool = Field(default=False, validation_alias=AliasChoices("PELAGIS_AGENT_WORKER_ENABLED", "agent_worker_enabled"))
    agent_poll_seconds: float = Field(default=3.0, validation_alias=AliasChoices("PELAGIS_AGENT_POLL_SECONDS", "agent_poll_seconds"))
    agent_max_steps: int = Field(default=8, validation_alias=AliasChoices("PELAGIS_AGENT_MAX_STEPS", "agent_max_steps"))
    # Which provider the agent's model (turns and mandate drafts) runs on.
    # Switching is env only (agent/llm.py).
    agent_provider: Literal["openai_compatible", "opencode_go", "gemini"] = Field(default="openai_compatible", validation_alias=AliasChoices("PELAGIS_AGENT_PROVIDER", "agent_provider"))
    # Knowledge cards (writer and claim verifier). Gemini by default: the
    # gateway caps a reply at 4,096 output tokens, too few for a card's reasoning.
    card_provider: Literal["gemini", "openai_compatible", "opencode_go"] = Field(default="gemini", validation_alias=AliasChoices("PELAGIS_CARD_PROVIDER", "card_provider"))
    # Per call while a lot is published and its card is made on the spot (no
    # retries); past it the lot gets the reference-notes card. The background
    # card job keeps its own timeout.
    card_publish_timeout_seconds: float = Field(default=20.0, gt=0, validation_alias=AliasChoices("PELAGIS_CARD_PUBLISH_TIMEOUT_SECONDS", "card_publish_timeout_seconds"))
    card_gemini_model: str = Field(default="gemini-3.5-flash-lite", validation_alias=AliasChoices("PELAGIS_CARD_GEMINI_MODEL", "card_gemini_model"))
    # Gateway calls in flight at once from one process. The gateway serves 5 per
    # workspace and queues 10 more for up to 60 s; 4 leaves one slot spare. A call
    # over this goes to Gemini, or waits without a Gemini key. 0: no limit.
    llm_max_concurrency: int = Field(default=4, ge=0, validation_alias=AliasChoices("PELAGIS_LLM_MAX_CONCURRENCY", "llm_max_concurrency"))
    # Any OpenAI-compatible gateway (Pelagis runs DeepSeek on one). Env only:
    # no built-in endpoint or model, so set a pinned model id, not an alias.
    llm_base_url: str = Field(default="", validation_alias=AliasChoices("PELAGIS_LLM_BASE_URL", "llm_base_url"))
    llm_api_key: SecretStr = Field(default=SecretStr(""), validation_alias=AliasChoices("PELAGIS_LLM_API_KEY", "llm_api_key"))
    llm_model: str | None = Field(default=None, validation_alias=AliasChoices("PELAGIS_LLM_MODEL", "llm_model"))
    # Per gateway call. A call still in the gateway's queue after this goes to
    # Gemini (queue_timeout) instead of waiting out the queue's 60 s.
    llm_timeout_seconds: float = Field(default=25.0, validation_alias=AliasChoices("PELAGIS_LLM_TIMEOUT_SECONDS", "llm_timeout_seconds"))
    # Reasoning models share the output budget; gateways that default to 1024
    # truncate card JSON (finish_reason="length", empty content).
    llm_max_completion_tokens: int | None = Field(default=8192, ge=1, validation_alias=AliasChoices("PELAGIS_LLM_MAX_COMPLETION_TOKENS", "llm_max_completion_tokens"))
    # A gateway call that times out, gets a 5xx or a 429 after its retries
    # goes once to this Gemini model, when GEMINI_API_KEY is set.
    llm_fallback: bool = Field(default=True, validation_alias=AliasChoices("PELAGIS_LLM_FALLBACK", "llm_fallback"))
    fallback_gemini_model: str = Field(default="gemini-3.5-flash-lite", validation_alias=AliasChoices("PELAGIS_FALLBACK_GEMINI_MODEL", "fallback_gemini_model"))
    # Overrides the selected provider's model. Blank: PELAGIS_OPENCODE_GO_MODEL
    # and _REASONING_EFFORT for opencode_go; PELAGIS_GEMINI_MODEL and Gemini's
    # own default effort for gemini.
    agent_model: str | None = Field(default=None, validation_alias=AliasChoices("PELAGIS_AGENT_MODEL", "agent_model"))
    agent_reasoning_effort: str | None = Field(default=None, validation_alias=AliasChoices("PELAGIS_AGENT_REASONING_EFFORT", "agent_reasoning_effort"))
    # responses | chat_completions | google_genai. Blank: responses for
    # opencode_go (as the card client), google_genai for gemini: its
    # OpenAI-compatible endpoint drops thought signatures, so multi-turn tool
    # calls fail with 400 (smoke test, 2026-12-19). See agent/llm.py.
    agent_transport: Literal["responses", "chat_completions", "google_genai"] | None = Field(default=None, validation_alias=AliasChoices("PELAGIS_AGENT_TRANSPORT", "agent_transport"))
    gemini_api_key: SecretStr = Field(default=SecretStr(""), validation_alias=AliasChoices("GEMINI_API_KEY", "gemini_api_key"))
    # No default: Gemini model ids change often and free-tier access differs
    # per model; scripts/agent_smoke_test.py lists the ids the key can use.
    gemini_model: str | None = Field(default=None, validation_alias=AliasChoices("PELAGIS_GEMINI_MODEL", "gemini_model"))
    gemini_base_url: str = Field(default="https://generativelanguage.googleapis.com/v1beta/openai/", validation_alias=AliasChoices("PELAGIS_GEMINI_BASE_URL", "gemini_base_url"))
    agent_run_timeout_seconds: int = Field(default=300, validation_alias=AliasChoices("PELAGIS_AGENT_RUN_TIMEOUT_SECONDS", "agent_run_timeout_seconds"))
    agent_event_max_age_seconds: int = Field(default=600, validation_alias=AliasChoices("PELAGIS_AGENT_EVENT_MAX_AGE_SECONDS", "agent_event_max_age_seconds"))
    agent_demo_mode: bool = Field(default=False, validation_alias=AliasChoices("PELAGIS_AGENT_DEMO_MODE", "agent_demo_mode"))
    # Mandate drafts call the model inside a request thread. At most this many at
    # once across the API (the rest get 429 at once), and this many per buyer per window.
    agent_draft_concurrency: int = Field(default=2, ge=1, validation_alias=AliasChoices("PELAGIS_AGENT_DRAFT_CONCURRENCY", "agent_draft_concurrency"))
    agent_draft_rate_per_buyer: int = Field(default=6, ge=1, validation_alias=AliasChoices("PELAGIS_AGENT_DRAFT_RATE_PER_BUYER", "agent_draft_rate_per_buyer"))
    agent_draft_rate_window_seconds: int = Field(default=600, ge=1, validation_alias=AliasChoices("PELAGIS_AGENT_DRAFT_RATE_WINDOW_SECONDS", "agent_draft_rate_window_seconds"))
    # The public demo accounts (rian/demo, dewi/demo) and the synthetic demo lots.
    # Off: neither is ever created, so a non-demo deployment has no shared logins.
    # On: they are seeded, and the deployment can be reset to that seed state
    # (POST /api/v1/demo/reset, and once a day at `demo_reset_at` by the demo-reset service).
    demo_data: bool = Field(default=False, validation_alias=AliasChoices("PELAGIS_DEMO_DATA", "demo_data"))
    demo_reset_at: time = Field(default=time(3, 0), validation_alias=AliasChoices("PELAGIS_DEMO_RESET_AT", "demo_reset_at"))
    demo_reset_timezone: str = Field(default="Asia/Jakarta", validation_alias=AliasChoices("PELAGIS_DEMO_RESET_TIMEZONE", "demo_reset_timezone"))
    # Web push (VAPID). Both keys blank: push is off and the app badge carries the queue.
    # Generate a pair with `python -m scripts.generate_vapid_keys`.
    vapid_public_key: str = Field(default="", validation_alias=AliasChoices("PELAGIS_VAPID_PUBLIC_KEY", "vapid_public_key"))
    vapid_private_key: SecretStr = Field(default=SecretStr(""), validation_alias=AliasChoices("PELAGIS_VAPID_PRIVATE_KEY", "vapid_private_key"))
    vapid_subject: str = Field(default="mailto:admin@pelagis.invalid", validation_alias=AliasChoices("PELAGIS_VAPID_SUBJECT", "vapid_subject"))

    @field_validator("agent_transport", "agent_model", "agent_reasoning_effort", "gemini_model", "llm_max_completion_tokens", mode="before")
    @classmethod
    def _blank_is_unset(cls, value):
        # .env.example lists these as `NAME=`; blank means "use the default".
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("demo_reset_at", mode="before")
    @classmethod
    def _clock_time(cls, value):
        # HH:MM only: pydantic would read a bare "3" as three seconds past midnight.
        return datetime.strptime(value.strip(), "%H:%M").time() if isinstance(value, str) else value

    @field_validator("demo_reset_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (KeyError, OSError) as error:
            raise ValueError(f"unknown time zone {value!r}") from error
        return value

    @property
    def cors_origins(self) -> list[str]:
        return parse_origins(self.cors_allow_origins)
