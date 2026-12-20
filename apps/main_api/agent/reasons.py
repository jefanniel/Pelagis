"""Proposal reasons: no quality or freshness claim the proposal's evidence does not back.

propose_bid and propose_substitute refuse such a reason (UNSUPPORTED_CLAIM).

No field the agent reads records quality, and a landing time is a time, not a
grade, so "kualitas baik" or "ikan segar" is always an invention. Saying when
the fish was landed is a fact, and needs `landed_at` in the evidence. Price
words ("harga terbaik") and an honest unknown ("kesegaran belum diketahui") pass.

It matches words, so it misses a claim phrased in words it does not list.
"""

from __future__ import annotations

import re

_CLAIMS = {
    "quality": re.compile(
        r"\b(?:ber)?(?:kualitas|mutu)(?:nya)?\b|\bpremium\b|\bprima\b|\bunggul(?:an)?\b|\bhigienis\b"
        r"|\blayak (?:konsumsi|olah)\b|\bquality\b"),
    "freshness": re.compile(r"\b(?:ke)?segar(?:an)?(?:nya)?\b|\bfresh(?:ness)?\b"),
    "landing time": re.compile(r"\b(?:di|men)darat(?:kan)?\b|\bpendaratan\b|\bbaru (?:ditangkap|tiba)\b"
                               r"|\bhasil tangkapan (?:baru|hari ini)\b"),
}
# "Bagus" and "baik" may praise the price, compare it ("lebih baik dari median")
# or describe a manner ("dengan baik"); none of those is about the fish.
_PRAISE = re.compile(r"(?<!dengan )\b(?:ter)?(?:bagus|baik)\b(?! (?:dari|daripada) (?:harga|median|batas|rata))")
_PRICE_BEFORE = re.compile(r"\b(?:harga|penawaran|tawaran|bid)(?:nya)?\b[^.,;:]{0,25}$")
# The unknown must be about the claim itself: "belum ada bid lain dan kualitas baik" is still a claim.
_UNKNOWN_AFTER = re.compile(r"^(?: \w+)?(?: \w+)? (?:tidak|belum) (?:diketahui|tercatat|tersedia|dicatat|ada (?:data|informasi))\b")
_UNKNOWN_BEFORE = re.compile(r"\b(?:tidak|belum|tanpa)(?: ada)? (?:data|informasi|keterangan|catatan)(?: \w+){0,2} $")


def unsupported_claims(reason: str, evidence: dict | None) -> list[str]:
    """The claims in `reason` that the evidence does not back, as "kind: words"."""
    landed = bool(((evidence or {}).get("lot") or {}).get("landed_at"))
    found = []
    for clause in re.split(r"[.,;](?!\d)", re.sub(r"\s+", " ", reason.casefold())):
        claims = [f"{kind}: {match[0]}" for kind, pattern in _CLAIMS.items() if not (kind == "landing time" and landed)
                  for match in pattern.finditer(clause)
                  if not (_UNKNOWN_AFTER.search(clause[match.end():]) or _UNKNOWN_BEFORE.search(clause[:match.start()]))]
        if not claims:
            claims = [f"quality: {match[0]}" for match in _PRAISE.finditer(clause)
                      if not _PRICE_BEFORE.search(clause[:match.start()])]
        found += claims
    return found
