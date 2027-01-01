"""Proposal reasons: no quality or freshness claim the proposal's evidence does not back.

propose_bid and propose_substitute refuse such a reason (UNSUPPORTED_CLAIM).

No field the agent reads records quality, and a landing time is a time, not a
grade, so "kualitas baik" or "ikan segar" is always an invention. Saying when
the fish was landed is a fact, and needs `landed_at` in the evidence. Price
words ("harga terbaik") and an honest unknown ("kesegaran belum diketahui") pass.

It matches words, so it misses a claim phrased in words it does not list.

Numbers: a reason that compares a price with the median, the starting price,
the cap or the highest bid ("di bawah", "di atas", "lebih murah", "lebih mahal",
"sama dengan") must be right about the numbers in the evidence. The price
compared is the per-kg amount the sentence names before the comparison, or the
proposal's own price when it names none or says "usulan". A reference the
evidence does not hold (no median with too few winning prices, no cap on
proposals stored before it was recorded) is not judged.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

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


def unsupported_claims(reason: str, evidence: dict | None, price_per_kg=None) -> list[str]:
    """The claims in `reason` that the evidence does not back, as "kind: words".

    `price_per_kg` is the proposal's price, the subject of a comparison whose
    sentence names no price of its own."""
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
    return found + wrong_comparisons(reason, evidence, price_per_kg)


_COMPARE = re.compile(r"(?<!tidak )(?<!bukan )\b(di bawah|di atas|lebih (?:murah|rendah|mahal|tinggi)|sama dengan"
                      r"|setara dengan)\b")
_DIRECTION = {"di bawah": "below", "lebih murah": "below", "lebih rendah": "below", "di atas": "above",
              "lebih mahal": "above", "lebih tinggi": "above", "sama dengan": "equal", "setara dengan": "equal"}
_REFERENCES = (
    ("median", re.compile(r"\bmedian\b")),
    ("harga awal", re.compile(r"\bharga (?:awal|buka|pembukaan)\b")),
    ("batas", re.compile(r"\bbatas\b(?! (?:anggaran|waktu|budget))")),
    ("penawaran tertinggi", re.compile(r"\b(?:penawaran|tawaran|harga|bid) tertinggi\b")),
)
_MONEY = re.compile(r"(rp\s?)?(\d+(?:,\d{1,2})?)\s*(ribu|rb|juta|jt)?\b")
_PER_KG = re.compile(r"^\s*(?:/|per\s)\s*kg")
_PROPOSAL = re.compile(r"\b(?:usulan|diusulkan|usulkan|penawaran ini|tawaran ini)\b")
_SCOPE_END = re.compile(r"[,(:]")


def _decimal(value) -> Decimal | None:
    try:
        return None if value is None else Decimal(str(value))
    except InvalidOperation:
        return None


def _rupiah(value: Decimal) -> str:
    whole = f"{value:,.0f}" if value == value.to_integral() else f"{value:,.2f}"
    return "Rp" + whole.replace(",", "_").replace(".", ",").replace("_", ".")


def _reference_values(evidence: dict | None) -> dict[str, Decimal | None]:
    evidence = evidence or {}
    benchmark, lot = evidence.get("benchmark") or {}, evidence.get("lot") or {}
    return {
        "median": _decimal(benchmark.get("median_per_kg")),
        "harga awal": _decimal(lot.get("starting_price_per_kg") or benchmark.get("starting_price_per_kg")),
        "batas": _decimal((evidence.get("mandate") or {}).get("max_price_per_kg")),
        "penawaran tertinggi": _decimal(lot.get("highest_per_kg") or benchmark.get("highest_per_kg")),
    }


def _per_kg_prices(sentence: str) -> list[tuple[int, int, Decimal]]:
    found = []
    for m in _MONEY.finditer(sentence):
        if not (m.group(1) or m.group(3)) or not _PER_KG.match(sentence[m.end():]):
            continue
        value = Decimal(m.group(2).replace(",", "."))
        value *= {"ribu": 1000, "rb": 1000, "juta": 1000000, "jt": 1000000}.get(m.group(3) or "", 1)
        found.append((m.start(), m.end(), value))
    return found


def wrong_comparisons(reason: str, evidence: dict | None, price_per_kg=None) -> list[str]:
    """Comparisons with a reference price that the evidence's numbers contradict, as "price: ..."."""
    refs = _reference_values(evidence)
    if not any(refs.values()):
        return []
    proposal = _decimal(price_per_kg)
    text = re.sub(r"\s+", " ", reason.casefold())
    text = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", text)  # Rp1.450.000 -> rp1450000
    found = []
    for sentence in re.split(r"[.!?;](?:\s+|$)", text):
        comparisons = list(_COMPARE.finditer(sentence))
        prices = _per_kg_prices(sentence)
        scopes = []
        for i, comp in enumerate(comparisons):
            stop = comparisons[i + 1].start() if i + 1 < len(comparisons) else len(sentence)
            end = _SCOPE_END.search(sentence, comp.end(), stop)
            scopes.append((comp.end(), end.start() if end else stop))
        for i, comp in enumerate(comparisons):
            scope = sentence[scopes[i][0]:scopes[i][1]]
            named = [(label, refs[label]) for label, pattern in _REFERENCES if pattern.search(scope) and refs[label]]
            if not named:
                continue
            earlier = [p for p in prices if p[1] <= comp.start()
                       and not any(a <= p[0] < b for a, b in scopes[:i])]
            subject = earlier[-1] if earlier else None
            if subject is None or _PROPOSAL.search(sentence[subject[1]:comp.start()]):
                value = proposal
            else:
                value = subject[2]
            if value is None:
                continue
            word = comp.group(1)
            for label, ref in named:
                holds = {"below": value < ref, "above": value > ref, "equal": value == ref}[_DIRECTION[word]]
                if not holds:
                    found.append(f"price: {_rupiah(value)} {word} {label} {_rupiah(ref)}")
    return found
