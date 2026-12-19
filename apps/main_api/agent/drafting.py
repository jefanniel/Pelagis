"""Mandate draft from the buyer's own words: one model call, nothing stored
(docs/agent-plan.md decision 13).

The model fills a single `submit_mandate_draft` tool call, the same
tool-calling path the smoke test checks on every provider. Code then
validates each field. A field the buyer did not state, or one that fails
validation, comes back null and is listed in `missing`, so the buyer fills it
in the form. Nothing is guessed: a spending limit the buyer never typed is not
filled in for them.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from langchain_core.messages import HumanMessage, SystemMessage

from apps.main_api.agent.records import SpeciesView

WIB = timezone(timedelta(hours=7), "WIB")
FIELDS = ("species_id", "target_kg", "max_price_per_kg", "budget_total", "deadline", "allow_substitutes")

SYSTEM = """You turn a fish buyer's request (usually Indonesian) into mandate fields for a procurement agent.
Call submit_mandate_draft exactly once.

Rules:
- Fill a field only from what the buyer wrote. Use null for anything not stated. Never invent a budget,
  a price cap, a quantity or a deadline.
- species_id must be one of the listed ids. Match common Indonesian names and spelling variants. Use null
  when the fish is not on the list.
- Amounts are rupiah. "85rb", "85 ribu" and "85.000" all mean 85000. "4 juta" means 4000000.
- Quantities are kilograms. "1 kuintal" is 100 kg, "1 ton" is 1000 kg.
- deadline is an ISO 8601 date-time with a +07:00 offset. Resolve relative dates ("besok", "Jumat",
  "minggu depan") from the current time given. A day with no time means 23:59 that day.
- allow_substitutes is true only when the buyer says another species is acceptable.
- note: one short Indonesian sentence on anything you could not map, otherwise null."""

DRAFT_TOOL = {
    "type": "function",
    "function": {
        "name": "submit_mandate_draft",
        "description": "Submit the mandate fields read from the buyer's request.",
        "parameters": {
            "type": "object",
            "properties": {
                "species_id": {"type": ["string", "null"]},
                "target_kg": {"type": ["number", "null"]},
                "max_price_per_kg": {"type": ["number", "null"]},
                "budget_total": {"type": ["number", "null"]},
                "deadline": {"type": ["string", "null"]},
                "allow_substitutes": {"type": "boolean"},
                "note": {"type": ["string", "null"]},
            },
            "required": list(FIELDS) + ["note"],
        },
    },
}


class DraftUnavailable(Exception):
    """No model configured, or it did not return a usable draft. Maps to HTTP 503:
    the buyer fills the form by hand."""


def _species_lines(species: list[SpeciesView]) -> str:
    return "\n".join(f"- {s.id}: {s.common_name_id} ({s.normalized_label})" for s in species)


def _positive(value, places: str) -> Decimal | None:
    try:
        amount = Decimal(str(value)).quantize(Decimal(places))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return amount if amount > 0 else None


def _deadline(value, now: datetime) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WIB)
    return parsed if parsed > now else None


def validate_draft(raw: dict, species: list[SpeciesView], now: datetime) -> dict:
    """Fields the buyer can submit as-is, and the ones they still have to fill."""
    known = {s.id for s in species}
    fields = {
        "species_id": raw.get("species_id") if raw.get("species_id") in known else None,
        "target_kg": _positive(raw.get("target_kg"), "0.001"),
        "max_price_per_kg": _positive(raw.get("max_price_per_kg"), "0.01"),
        "budget_total": _positive(raw.get("budget_total"), "0.01"),
        "deadline": _deadline(raw.get("deadline"), now),
        "allow_substitutes": raw.get("allow_substitutes") is True,
    }
    warnings = []
    if raw.get("deadline") and fields["deadline"] is None:
        warnings.append("Tenggat yang terbaca sudah lewat atau tidak jelas.")
    if raw.get("species_id") and fields["species_id"] is None:
        warnings.append("Jenis ikan tidak ada di daftar Pelagis.")
    price, kg, budget = fields["max_price_per_kg"], fields["target_kg"], fields["budget_total"]
    if price and kg and budget and budget < price * kg:
        warnings.append("Anggaran lebih kecil dari target kg dikali batas harga, jadi target mungkin tidak tercapai.")
    note = raw.get("note").strip() if isinstance(raw.get("note"), str) else ""
    if note.lower() not in ("", "null", "none", "-", "tidak ada"):  # models write placeholders
        warnings.append(note[:200])
    return {
        "fields": {k: (str(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, datetime) else v)
                   for k, v in fields.items()},
        "missing": [k for k in FIELDS if fields[k] is None],
        "warnings": warnings,
    }


def draft_mandate(llm, instruction: str, species: list[SpeciesView], now: datetime) -> dict:
    """One model call. Raises DraftUnavailable when the model gives no tool call."""
    human = json.dumps({"now": now.astimezone(WIB).isoformat(), "weekday": now.astimezone(WIB).strftime("%A"),
                        "buyer_request": instruction}, ensure_ascii=False)
    try:
        reply = llm.bind_tools([DRAFT_TOOL]).invoke([
            SystemMessage(SYSTEM + "\n\nSpecies on Pelagis:\n" + _species_lines(species)),
            HumanMessage(human),
        ])
    except Exception as exc:  # provider errors: the form still works without a draft
        raise DraftUnavailable(f"draft model call failed: {type(exc).__name__}") from exc
    calls = [c for c in (getattr(reply, "tool_calls", None) or []) if c.get("name") == "submit_mandate_draft"]
    if not calls:
        raise DraftUnavailable("the model returned no draft")
    return validate_draft(calls[0].get("args") or {}, species, now)
