"""Text the buyer reads: no em dash (docs/writing-style.md).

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
