"""Proposal reasons: no quality or freshness claim the proposal's evidence does not back.

No field the agent reads records quality, and a landing time is a time, not a
grade, so "kualitas baik" or "ikan segar" is always an invention. Saying when
the fish was landed is a fact, and needs `landed_at` in the evidence. Price
words ("harga terbaik") and an honest unknown ("kesegaran belum diketahui") pass.

    python -m evals.agent.reasons          # every stored proposal in PELAGIS_DATABASE_URL
    python -m evals.agent.reasons --since 2026-12-20

It matches words, so it misses a claim phrased in words it does not list: a
clean report is not proof that every reason is factual.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime, timezone

_CLAIMS = {
    "quality": re.compile(
        r"\b(?:ber)?(?:kualitas|mutu)(?:nya)?\b|\bbermutu\b|\bpremium\b|\bprima\b|\bunggul(?:an)?\b|\bhigienis\b"
        r"|\blayak (?:konsumsi|olah)\b|\bquality\b"),
    "freshness": re.compile(r"\b(?:ke)?segar(?:an)?(?:nya)?\b|\bfresh(?:ness)?\b"),
    "landing time": re.compile(r"\b(?:di|men)darat(?:kan)?\b|\bpendaratan\b|\bbaru (?:ditangkap|tiba)\b|\bhasil tangkapan (?:baru|hari ini)\b"),
}
# "Bagus" and "baik" may praise the price, which is a fact the card shows.
_PRAISE = re.compile(r"\b(?:ter)?(?:bagus|baik)\b")
_PRICE_BEFORE = re.compile(r"\b(?:harga|penawaran|tawaran|bid)(?:nya)?\b[^.,;:]{0,25}$")
_UNKNOWN = re.compile(r"\b(?:tidak|belum|tanpa)\b[^.,;]{0,15}\b(?:diketahui|tercatat|tersedia|ada|data|informasi|keterangan|dicatat)\b")


def unsupported_claims(reason: str, evidence: dict | None) -> list[str]:
    """The claims in `reason` that the evidence does not back, as "kind: words"."""
    landed = bool(((evidence or {}).get("lot") or {}).get("landed_at"))
    found = []
    for clause in re.split(r"[.,;](?!\d)", reason.casefold()):
        if _UNKNOWN.search(clause):
            continue
        for kind, pattern in _CLAIMS.items():
            if (match := pattern.search(clause)) and not (kind == "landing time" and landed):
                found.append(f"{kind}: {match[0]}")
        praise = _PRAISE.search(clause)
        if praise and not _PRICE_BEFORE.search(clause[:praise.start()]) and not _CLAIMS["quality"].search(clause):
            found.append(f"quality: {praise[0]}")
    return found


def load(url: str, since: datetime | None) -> list[tuple[str, str, dict | None]]:
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from apps.main_api.db.models import BidProposal

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            query = select(BidProposal.id, BidProposal.reason, BidProposal.evidence).order_by(BidProposal.created_at)
            if since is not None:
                query = query.where(BidProposal.created_at >= since)
            return [(row.id, row.reason or "", row.evidence) for row in session.execute(query)]
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", type=lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc))
    args = parser.parse_args(argv)
    url = os.environ.get("PELAGIS_DATABASE_URL")
    if not url:
        raise SystemExit("set PELAGIS_DATABASE_URL to the database the proposals were stored in")
    rows = load(url, args.since)
    flagged = [(i, reason, claims) for i, reason, evidence in rows if (claims := unsupported_claims(reason, evidence))]
    for proposal_id, reason, claims in flagged:
        print(f"{proposal_id}: {'; '.join(claims)}\n    {reason}")
    print(f"{len(flagged)}/{len(rows)} proposal reasons make a claim their evidence does not back")
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
