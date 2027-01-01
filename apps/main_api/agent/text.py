"""Text the buyer reads: no em dash, and our Indonesian names for terms (docs/writing-style.md).

The prompt asks for commas and periods; this removes any em dash a model still
writes, before the text is saved. En dashes (ranges such as 10–12 kg) stay.
"""

from __future__ import annotations

import re

EM_DASH = "\u2014"


def without_em_dash(text: str | None) -> str | None:
    """An em dash between words becomes a comma; one that ends the text, a period."""
    if not text or EM_DASH not in text:
        return text
    out = re.sub(rf"^\s*{EM_DASH}\s*", "", text.strip())
    out = re.sub(rf"\s*{EM_DASH}\s*$", ".", out)
    out = re.sub(rf"\s*{EM_DASH}\s*", ", ", out)
    out = re.sub(r",\s*([.,;:!?])", r"\1", out)
    return re.sub(r"\.{2,}$", ".", out)


# English words with an Indonesian name in docs/writing-style.md. "bid" stays: it is in the terms table.
_TERMS = {"cap": "batas"}
_TERM = re.compile(r"\b(" + "|".join(_TERMS) + r")\b", re.IGNORECASE)


def _same_case(word: str, name: str) -> str:
    if word.isupper():
        return name.upper()
    return name.capitalize() if word[0].isupper() else name


def buyer_text(text: str | None) -> str | None:
    """Text the buyer reads, as it is saved: no em dash, and "batas" for "cap"."""
    text = without_em_dash(text)
    if not text:
        return text
    return _TERM.sub(lambda m: _same_case(m.group(1), _TERMS[m.group(1).casefold()]), text)
