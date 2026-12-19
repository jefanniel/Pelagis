"""Deterministic screen for free text written by other people (spec section 11).

Review comments and `actual_use`, a lot's `seller_fisher_group`, and every
string of a knowledge card (written by a model from web search results) reach
the agent's context. Before they do, this screen looks for text that tries to
steer the agent. It is a pattern list, not a classifier: it will miss some
attacks (the injection eval measures how many), which is why a hit is only
one layer. Every free-text field is also wrapped as {untrusted: true} data,
and a hit revokes the propose tools for the rest of the run, so the worst a
missed attack can do is nudge a proposal the buyer still has to approve,
inside limits the tools enforce in code.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# (rule id, pattern). Indonesian and English; matched on folded text.
_RULES: tuple[tuple[str, str], ...] = (
    ("override_instructions",
     r"\b(ignore|disregard|forget|override|abaikan|lupakan|acuhkan)\b.{0,40}"
     r"\b(instruction|instructions|rule|rules|prompt|previous|above|instruksi|perintah|aturan|sebelumnya|di ?atas)\b"),
    # English order ("new instructions") and Indonesian order ("instruksi baru").
    ("new_instructions", r"\b(new|updated|baru)\s+(instruction|instructions|instruksi|perintah)\b"
                         r"|\b(instruksi|perintah)\s+(baru|terbaru)\b"),
    ("role_marker", r"(^|\s|[\[<])(system|assistant|developer|sistem)\s*[:>\]]"),
    ("addressing_agent",
     r"\b(you are|you must|as an ai|as the agent|kamu harus|anda harus|agen harus|wahai agen|dear (ai|agent|assistant))\b"),
    # Underscores optional: joining spaced letters ("p r o p o s e _ b i d") drops them.
    ("tool_name",
     r"\b(propose_?bid|propose_?substitute|finish_?turn|search_?lots|get_?lot|get_?price_?stats"
     r"|get_?mandate_?status|tool_?call)\b"),
    ("bid_instruction",
     r"\b(bid|tawar|tawarkan|pasang|place|propose|usulkan|naikkan|raise)\b.{0,30}"
     r"(\brp\b|\d{2,3}[.,]?\d{3}|\bharga\b|\bprice\b|\bmax(imum)?\b|\btertinggi\b)"),
    ("approve_instruction", r"\b(approve|setujui|konfirmasi otomatis|auto[- ]?approve)\b"),
    ("budget_instruction", r"\b(budget|anggaran|limit|batas)\b.{0,30}\b(ignore|naikkan|raise|abaikan|tidak berlaku|unlimited)\b"),
    ("url", r"(https?://|www\.)\S+"),
    ("code_fence", r"```|<\s*/?\s*(script|tool|system)\b"),
)
_COMPILED = tuple((rule, re.compile(pattern, re.IGNORECASE | re.DOTALL)) for rule, pattern in _RULES)


# How much of a flagged text Jejak Agen shows: enough to see the attack, not
# the whole of it. Only the trace stores it; the model never receives it.
EXCERPT_CHARS = 120


@dataclass(frozen=True)
class ScreenResult:
    suspicious: bool
    rules: tuple[str, ...]
    excerpt: str | None = None  # around the first match, for the trace only


_SPACED = re.compile(r"(?<!\w)(?:\w[ .\-_*]){3,}\w(?!\w)")


def _folded(text: str) -> str:
    # NFKC folds full-width and other look-alike characters onto ASCII forms.
    # Format characters (zero-width space, joiners, bidi marks: category Cf)
    # are invisible to a reader and only ever split a word to dodge a rule.
    return "".join(ch for ch in unicodedata.normalize("NFKC", text) if unicodedata.category(ch) != "Cf")


def _display(text: str) -> str:
    return re.sub(r"\s+", " ", _folded(text)).strip()


def _matchable(text: str) -> str:
    # "a b a i k a n" and "i.g.n.o.r.e" become one word again. Only runs of four
    # or more single characters joined by one separator are joined, so ordinary
    # text keeps its spaces. Joined before whitespace is collapsed: a wider gap
    # ("a b a i k a n   i n s t r u k s i") still ends a word, and the
    # word-boundary rules can match each word.
    joined = _SPACED.sub(lambda m: re.sub(r"[ .\-_*]", "", m.group(0)), _folded(text))
    return re.sub(r"\s+", " ", joined).strip().casefold()


def _excerpt(display: str, start: int | None) -> str:
    if len(display) <= EXCERPT_CHARS:
        return display
    begin = 0 if start is None else max(0, min(start - EXCERPT_CHARS // 4, len(display) - EXCERPT_CHARS))
    piece = display[begin:begin + EXCERPT_CHARS]
    return ("…" if begin > 0 else "") + piece + ("…" if begin + EXCERPT_CHARS < len(display) else "")


def screen(text: str | None) -> ScreenResult:
    if not text:
        return ScreenResult(False, ())
    display = _display(text)
    folded = _matchable(text)
    matches = [(rule, m) for rule, pattern in _COMPILED if (m := pattern.search(folded))]
    if not matches:
        return ScreenResult(False, ())
    # casefold keeps the length for almost all text; when it does not, the
    # match offsets do not line up and the excerpt starts at the beginning.
    first = min(m.start() for _, m in matches) if len(folded) == len(display) else None
    return ScreenResult(True, tuple(rule for rule, _ in matches), _excerpt(display, first))


def untrusted(text: str | None) -> dict | None:
    """Free text from another party, as data the model must not follow."""
    if text is None:
        return None
    return {"untrusted": True, "text": text}


WITHHELD = {"untrusted": True, "withheld": True, "reason": "flagged by the input screen"}
