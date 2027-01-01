"""The chat model one knowledge card runs on."""


def card_llm(deps, settings, session_id: str | None, publishing: bool = False):
    """The injected LLM port when present (tests, alternative providers; W2),
    else the PELAGIS_CARD_PROVIDER client built from settings with this card's
    session id: Gemini by default; the OpenAI-compatible gateway (with the Gemini
    fallback) or OpenCode Go when set. None when that provider has no key.

    `publishing`: the card made while a lot is published, with a short timeout
    and no retries (PELAGIS_CARD_PUBLISH_TIMEOUT_SECONDS)."""
    if getattr(deps, "llm", None) is not None:
        return deps.llm
    if settings is None:
        return None
    from apps.main_api.agent.llm import make_card_llm

    return make_card_llm(settings, session_id, publishing=publishing)
