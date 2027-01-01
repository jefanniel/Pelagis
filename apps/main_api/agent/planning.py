"""Which open lots together cover the remaining kg best.

A lot is sold whole, so the target is rarely hit exactly. The rule: the
combination closest to the remaining kg without exceeding it, and one lot over
only when no single lot fits and going over lands as close to the target as
stopping short. Approval refuses anything further over (agent/approval.py). Ties go to the cheaper combination, then to the
lots ending sooner. This is a suggestion the model reads; the hard limit, one
lot over the target, stays in propose_bid (TARGET_MET).
"""

from __future__ import annotations

from decimal import Decimal

from apps.main_api.agent.accounting import kilos, may_cover

# Distinct kg totals kept per lot. Only dozens of odd-sized lots reach it, and
# then the fullest totals are the ones worth keeping.
MAX_TOTALS = 2000


def best_combination(lots: list[dict], remaining_kg: Decimal, budget: Decimal) -> list[dict]:
    """`lots` are eligible_lots() rows, soonest-ending first; the result keeps that order."""
    if remaining_kg <= 0:
        return []
    sized = [(i, Decimal(lot["quantity_kg"]), Decimal(lot["min_valid_bid_per_kg"])) for i, lot in enumerate(lots)]
    sized = [(i, kg, kg * price) for i, kg, price in sized if kg * price <= budget]
    fitting = [row for row in sized if row[1] <= remaining_kg]
    if not fitting:
        over = min((row for row in sized if may_cover(row[1], remaining_kg)), key=lambda row: (row[1], row[2], row[0]), default=None)
        return [] if over is None else [lots[over[0]]]

    best: dict[Decimal, tuple[Decimal, tuple[int, ...]]] = {Decimal("0"): (Decimal("0"), ())}
    for i, kg, cost in fitting:
        for total, (spent, chosen) in list(best.items()):
            candidate = (spent + cost, (*chosen, i))
            if total + kg > remaining_kg or candidate[0] > budget:
                continue
            if total + kg not in best or candidate < best[total + kg]:
                best[total + kg] = candidate
        if len(best) > MAX_TOTALS:
            best = {total: best[total] for total in sorted(best, reverse=True)[:MAX_TOTALS]}
    return [lots[i] for i in best[max(best)][1]]


def describe(combination: list[dict], remaining_kg: Decimal) -> dict:
    """The suggestion as the model reads it."""
    return {"lots": combination,
            "total_kg": str(kilos(sum((Decimal(lot["quantity_kg"]) for lot in combination), Decimal("0")))),
            "remaining_kg": str(kilos(remaining_kg)),
            # eligible_lots() has already checked both, at the lowest valid bid.
            "within_cap_and_budget": True}


def fits(combination: list[dict], remaining_kg: Decimal) -> bool:
    return bool(combination) and sum(Decimal(lot["quantity_kg"]) for lot in combination) <= remaining_kg
