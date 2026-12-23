"""The chat model one knowledge card runs on."""


def card_llm(deps, settings, session_id: str | None):
    """The injected LLM port when present (tests, alternative providers; W2),
    else the PELAGIS_CARD_PROVIDER client (the OpenAI-compatible gateway by default, with the Gemini
    fallback) built from settings with this card's session id. None when that
    provider has no key."""
    if getattr(deps, "llm", None) is not None:
        return deps.llm
    if settings is None:
        return None
    from apps.main_api.agent.llm import make_card_llm

    return make_card_llm(settings, session_id)
