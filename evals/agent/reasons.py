"""Stored proposal reasons that make a quality or freshness claim their evidence does not back.

The propose tools already refuse these (agent/reasons.py), so this finds
proposals stored before that gate, or a gate that stopped working.

    python -m evals.agent.reasons          # every stored proposal in PELAGIS_DATABASE_URL
    python -m evals.agent.reasons --since 2026-12-20

The check matches words: a clean report is not proof that every reason is factual.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

from apps.main_api.agent.reasons import unsupported_claims


def load(url: str, since: datetime | None) -> list[tuple[str, str, dict | None, object]]:
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from apps.main_api.db.models import BidProposal

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            query = select(BidProposal.id, BidProposal.reason, BidProposal.evidence,
                           BidProposal.price_per_kg).order_by(BidProposal.created_at)
            if since is not None:
                query = query.where(BidProposal.created_at >= since)
            return [(row.id, row.reason or "", row.evidence, row.price_per_kg) for row in session.execute(query)]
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
    flagged = [(i, reason, claims) for i, reason, evidence, price in rows
               if (claims := unsupported_claims(reason, evidence, price))]
    for proposal_id, reason, claims in flagged:
        print(f"{proposal_id}: {'; '.join(claims)}\n    {reason}")
    print(f"{len(flagged)}/{len(rows)} proposal reasons make a claim their evidence does not back")
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
