"""The run's step log (agent_steps), which Jejak Agen renders.

Every tool call goes through `run_tool`, which writes the `tool_call` step
and, right after it, one `screener` step per piece of free text the screen
withheld during that call. The screener step carries the field it came from,
the rules that matched and a short excerpt, so the moment an injection is
caught is on the timeline next to the tool call that read it.
"""

from __future__ import annotations

import time

from apps.main_api.agent.tools import Tool, ToolContext, call_tool

SCREENER_REJECTION = "UNTRUSTED_TEXT_WITHHELD"


class StepRecorder:
    """Appends steps to one run with consecutive indexes."""

    def __init__(self, repo, run_id: str, start_index: int = 0):
        self.repo = repo
        self.run_id = run_id
        self.next_index = start_index

    def record(self, kind: str, status: str, *, tool_name: str | None = None, args: dict | None = None,
               result: dict | None = None, rejection_code: str | None = None, latency_ms: int | None = None):
        step = self.repo.record_step(
            self.run_id, self.next_index, kind, status, tool_name=tool_name, args=args, result=result,
            rejection_code=rejection_code, latency_ms=latency_ms,
        )
        self.next_index += 1
        return step


def run_tool(recorder: StepRecorder, ctx: ToolContext, tools: dict[str, Tool], name: str,
             raw_args: dict | None) -> dict:
    """Call one tool and log it: a `tool_call` step, then a `screener` step per new hit."""
    hits_before = len(ctx.screener_hits)
    started = time.perf_counter()
    result = call_tool(ctx, tools, name, raw_args)
    latency_ms = int((time.perf_counter() - started) * 1000)
    if result["ok"]:
        recorder.record("tool_call", "ok", tool_name=name, args=raw_args or {}, result=result,
                        latency_ms=latency_ms)
    else:
        recorder.record("tool_call", "rejected", tool_name=name, args=raw_args or {}, result=result,
                        rejection_code=result["error"]["code"], latency_ms=latency_ms)
    for hit in ctx.screener_hits[hits_before:]:
        action = ("withheld from the model; propose tools revoked for this run" if hit.get("revoked", True)
                  else "left out of the result; the model never saw it, propose tools stay on")
        recorder.record("screener", "rejected", tool_name=name, rejection_code=SCREENER_REJECTION,
                        result={**hit, "action": action})
    return result
