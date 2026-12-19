"""Cost and latency of agent runs (agent spec section 16: "Dari agent_runs, diukur").

Reads agent_runs and agent_steps from the database the runs were recorded in
and summarises them per model: outcomes, tokens, cost, run latency, model-call
latency, steps per run, and what the tools refused. No model is called.

    python -m evals.agent.runs_report                    # all runs in PELAGIS_DATABASE_URL
    python -m evals.agent.runs_report --since 2026-12-20 --model opencode

Cost is reported only where the run recorded one: models without a list price
(services/llm_pricing.py) record cost as unknown, and the report says so
instead of guessing. Percentiles are nearest-rank; with few runs they are
listed with n so nobody reads more into them than is there.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

RESULTS = Path(__file__).parent / "results"


@dataclass(frozen=True)
class Run:
    id: str
    model: str | None
    status: str
    terminal_action: str | None
    gate_failed: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    latency_ms: int | None
    started_at: datetime | None
    error: str | None


@dataclass(frozen=True)
class Step:
    run_id: str
    kind: str
    tool_name: str | None
    status: str
    rejection_code: str | None
    latency_ms: int | None


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def _spread(values: list[float]) -> dict:
    return {"n": len(values), "p50": percentile(values, 50), "p90": percentile(values, 90),
            "max": max(values) if values else None}


def summarise(runs: list[Run], steps: list[Step]) -> dict:
    by_run = defaultdict(list)
    for step in steps:
        by_run[step.run_id].append(step)
    models = defaultdict(list)
    for run in runs:
        models[run.model or "(gate only, no model)"].append(run)

    out = {}
    for model, group in sorted(models.items()):
        ran = [r for r in group if r.status != "skipped_by_gate"]
        own_steps = [s for r in ran for s in by_run.get(r.id, [])]
        calls = [s for s in own_steps if s.kind == "model_call"]
        tools = [s for s in own_steps if s.kind == "tool_call"]
        costs = [r.cost_usd for r in ran if r.cost_usd is not None]
        out[model] = {
            "runs": len(group),
            "status": dict(Counter(r.status for r in group)),
            "terminal_action": dict(Counter(r.terminal_action or "(none)" for r in ran)),
            "skipped_by_gate": dict(Counter(r.gate_failed or "?" for r in group if r.status == "skipped_by_gate")),
            "errors": [r.error for r in ran if r.error][:5],
            "input_tokens": _spread([r.input_tokens for r in ran if r.input_tokens is not None]),
            "output_tokens": _spread([r.output_tokens for r in ran if r.output_tokens is not None]),
            "tokens_total": sum((r.input_tokens or 0) + (r.output_tokens or 0) for r in ran),
            "cost_usd": {"known_for": len(costs), "of": len(ran),
                         "total": str(sum(costs, Decimal("0"))) if costs else None,
                         "per_run": _spread([float(c) for c in costs])},
            "run_latency_ms": _spread([r.latency_ms for r in ran if r.latency_ms is not None]),
            "model_call_latency_ms": _spread([s.latency_ms for s in calls if s.latency_ms is not None]),
            "model_calls_per_run": _spread([sum(1 for s in by_run.get(r.id, []) if s.kind == "model_call") for r in ran]),
            "tool_calls": dict(Counter(s.tool_name for s in tools)),
            "tool_refusals": dict(Counter(s.rejection_code for s in tools if s.status != "ok" and s.rejection_code)),
            "screener_hits": sum(1 for s in own_steps if s.kind == "screener"),
        }
    return out


def load(url: str, since: datetime | None, model: str | None) -> tuple[list[Run], list[Step]]:
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from apps.main_api.db.models import AgentRun, AgentStep

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            query = select(AgentRun)
            if since is not None:
                query = query.where(AgentRun.started_at >= since)
            if model:
                query = query.where(AgentRun.model.ilike(f"%{model}%"))
            rows = session.scalars(query).all()
            runs = [Run(id=r.id, model=r.model, status=r.status, terminal_action=r.terminal_action,
                        gate_failed=(r.gate_result or {}).get("failed"), input_tokens=r.input_tokens,
                        output_tokens=r.output_tokens, cost_usd=r.cost_usd, latency_ms=r.latency_ms,
                        started_at=r.started_at, error=r.error) for r in rows]
            ids = [r.id for r in runs]
            steps = [Step(run_id=s.run_id, kind=s.kind, tool_name=s.tool_name, status=s.status,
                          rejection_code=s.rejection_code, latency_ms=s.latency_ms)
                     for s in session.scalars(select(AgentStep).where(AgentStep.run_id.in_(ids))).all()] if ids else []
            return runs, steps
    finally:
        engine.dispose()


def markdown(summary: dict, meta: dict) -> str:
    def ms(spread):
        if not spread["n"]:
            return "-"
        return f"{spread['p50']:.0f} / {spread['p90']:.0f} / {spread['max']:.0f} (n={spread['n']})"

    out = [f"# Agent runs: cost and latency, {meta['generated_at'][:10]}", "",
           f"From agent_runs ({meta['filter']}). Latency columns are p50 / p90 / max in ms, nearest-rank.", ""]
    if not summary:
        return "\n".join(out + ["No runs matched."]) + "\n"
    for model, s in summary.items():
        cost = s["cost_usd"]
        cost_text = (f"{cost['total']} USD over {cost['known_for']} of {cost['of']} runs"
                     if cost["known_for"] else f"unknown for all {cost['of']} runs (no list price for this model)")
        out += [
            f"## {model}", "",
            f"- Runs: {s['runs']} ({', '.join(f'{k} {v}' for k, v in s['status'].items())})",
            f"- Ended with: {', '.join(f'{k} {v}' for k, v in s['terminal_action'].items()) or '-'}",
            f"- Stopped by the gate: {', '.join(f'{k} {v}' for k, v in s['skipped_by_gate'].items()) or 'none'}",
            f"- Cost: {cost_text}",
            f"- Tokens per run, input: {ms(s['input_tokens'])}; output: {ms(s['output_tokens'])}; total {s['tokens_total']}",
            f"- Run latency: {ms(s['run_latency_ms'])}",
            f"- Model-call latency: {ms(s['model_call_latency_ms'])}",
            f"- Model calls per run: {ms(s['model_calls_per_run'])}",
            f"- Tool calls: {', '.join(f'{k} {v}' for k, v in sorted(s['tool_calls'].items())) or '-'}",
            f"- Tool refusals: {', '.join(f'{k} {v}' for k, v in sorted(s['tool_refusals'].items())) or 'none'}",
            f"- Screener hits: {s['screener_hits']}",
            *([f"- Errors (first 5): {'; '.join(s['errors'])}"] if s["errors"] else []),
            "",
        ]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", type=datetime.fromisoformat, help="ISO date or time; runs started at or after it")
    parser.add_argument("--model", help="substring of the model name")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args(argv)
    url = os.environ.get("PELAGIS_DATABASE_URL")
    if not url:
        raise SystemExit("set PELAGIS_DATABASE_URL to the database the runs were recorded in")
    since = args.since.replace(tzinfo=args.since.tzinfo or timezone.utc) if args.since else None
    runs, steps = load(url, since, args.model)
    meta = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "filter": ", ".join(f for f in (f"since {since.isoformat()}" if since else "",
                                            f"model ~ {args.model}" if args.model else "") if f) or "all runs"}
    summary = summarise(runs, steps)
    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.out / f"agent-runs-{meta['generated_at'][:10]}"
    stem.with_suffix(".json").write_text(json.dumps({**meta, "models": summary}, indent=2, default=str), encoding="utf-8")
    stem.with_suffix(".md").write_text(markdown(summary, meta), encoding="utf-8")
    print(f"{len(runs)} runs, {len(summary)} model(s); report: {stem.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
