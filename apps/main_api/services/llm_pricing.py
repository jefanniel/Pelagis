"""LLM list prices, so agent runs and the cost eval price tokens the same way.

OpenCode Go list prices, USD per 1M tokens (opencode.ai/docs/go, read 2026-09-26),
<=272K-token context tier; (input, output, cached input). Gemini is not listed:
its free tier costs nothing and its paid prices were not checked, so Gemini runs
record cost as unknown (None) rather than a guess. So does DeepSeek on Aivokey
(deepseek-v4.1-flash-1214): Aivokey publishes no price for it that we could find.
"""

from __future__ import annotations

from decimal import Decimal

PRICES: dict[str, tuple[float, float, float]] = {
    "gpt-5.6-luna": (0.20, 1.20, 0.02),
    "gpt-6-luna": (0.10, 0.50, 0.01),
    "glm-5.3-flash": (0.15, 0.50, 0.03),
    "glm-5.2": (1.40, 4.40, 0.26),
    "kimi-k2.6": (0.95, 4.00, 0.16),
    "deepseek-v4.1-flash": (0.30, 1.20, 0.006),  # peak tier (off-peak is half)
}


def price(model: str, input_tokens: int, cached: int, output: int) -> float:
    p_in, p_out, p_cache = PRICES[model]
    return ((input_tokens - cached) * p_in + cached * p_cache + output * p_out) / 1_000_000


def run_cost_usd(model: str, input_tokens: int, cached: int, output: int) -> Decimal | None:
    """Cost of a run in USD to 6 places, or None for a model with no recorded price."""
    if model not in PRICES:
        return None
    return Decimal(str(price(model, input_tokens, cached, output))).quantize(Decimal("0.000001"))
