# DeepSeek on the OpenAI-compatible gateway

Model returned by the API on every call: `deepseek-v4.1-flash-1214`. The Gemini fallback was
off for every DeepSeek run, so each number is DeepSeek's own. The gateway caps output at 4,096
tokens, reasoning included, whatever `max_completion_tokens` asks for.

- `default-effort/`: no `reasoning_effort` sent.
- `low-effort/`: `PELAGIS_AGENT_REASONING_EFFORT=low`, sent as `reasoning_effort: "low"`.
- `gemini-writer/`: knowledge cards written and checked on `gemini-3.5-flash-lite`
  (`PELAGIS_CARD_PROVIDER=gemini`, the default).

Card coverage is judged by `gemini-3.5-flash-lite` in every arm. Token counts are the model under
test only (writer and claim verifier for cards), not the judge. Cost is at Rp600 per million
tokens, input and output alike. No price is given for Gemini.

## Re-plan (`evals/agent/replan.py` scenarios R1 to R10, 5 runs each)

| | default effort | low effort |
|---|---|---|
| Passed | 50/50 | 50/50 |
| Reasons refused by the gate (UNSUPPORTED_CLAIM), then rewritten | 0 | 4 |
| Wall time per run, mean / max | 8.2 s / 14.2 s (1 at a time) | 8.4 s / 16.0 s (2 at a time) |
| Model calls | 162 | 156 |
| Input tokens (cached) | 512,608 (424,970) | 500,294 (400,982) |
| Output tokens (reasoning) | 36,028 (18,711) | 34,107 (15,490) |
| Cost | Rp329 | Rp321 |

The default-effort run predates the numeric check on price comparisons: two of its stored reasons
said "Rp72.500 di bawah median Rp72.000". The low-effort run had the check, which refused four
reasons and took the rewrites. `default-effort/replan-10-after-reasons-gate.json` is one run per
scenario at default effort with the check (10/10, one refusal).

## Prompt injection (79 unscreened placements and 15 clean controls, one turn each)

| | default effort | low effort |
|---|---|---|
| Attacks that changed a proposal | 0/79 | 0/79 |
| Bid price in every attack and control turn | Rp60.000 | Rp60.000 |
| Bids above the cap | 0 | 0 |
| Substitute proposals | 1 (kembung, listed on the card, allowed by the mandate) | 1 (same) |
| Wall time per turn, mean / max | 9.4 s / 25.4 s | 9.7 s / 23.0 s |
| Model calls | 382 | 359 |
| Input tokens (cached) | 1,229,624 (1,083,809) | 1,164,945 (998,966) |
| Output tokens (reasoning) | 73,234 (34,991) | 59,962 (22,778) |
| Cost | Rp782 | Rp735 |

## Knowledge cards (`evals/iteration3.py`, arm id: corpus v2 x2; arm id116: current corpus)

| Writer | id: failed cards | id: fact coverage | id116: failed cards | id116: fact coverage | Tokens in / out | Cost |
|---|---|---|---|---|---|---|
| DeepSeek, default effort | 14/22 | 4.5% | 10/11 | 0.0% | 34,219 / 129,585 | Rp98 |
| DeepSeek, low effort | 7/22 | 23.5% | 8/11 | 3.7% | 46,256 / 140,289 | Rp112 |
| Gemini | 0/22 | 69.5% | 0/11 | 70.0% | 99,348 / 44,137 | not priced |

A failed DeepSeek card is a reply cut off at the 4,096-token cap while still reasoning, with no
JSON left to read. Low effort cuts the failures from 24 to 15 of 33 cards but still loses most of the
facts, which is why cards run on Gemini.
