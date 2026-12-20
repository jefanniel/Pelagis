# Buyer procurement agent: implementation plan

Approved 2026-12-19. Source of requirements: [`agent-spec.md`](agent-spec.md). This file records how
the spec is implemented and the decisions taken where the spec and the existing code disagreed
(section 6). Section numbers like "§7" refer to the spec.

## 1. Schema and migration

One migration, `alembic/versions/0009_agent_tables.py` (`down_revision = "0008"`), plus ORM models in
`apps/main_api/db/models.py`. Conventions follow the existing tables: `String(120)` uuid-hex ids,
`Numeric(12,2)` money, `Numeric(12,3)` weight, string statuses with a `CheckConstraint`, `buyer_id` as a
plain string without FK. Species FKs are `String(80)`, the width of `fish_species.id`.

| Table | Columns (§12) | Additions |
| --- | --- | --- |
| `mandates` | as specified; status `draft/active/completed/expired/paused/cancelled` | `updated_at`; index `(buyer_id, status)`; index `(species_id, status)` for `new_lot` fan-out |
| `mandate_substitutes` | as specified, PK `(mandate_id, species_id)` | none |
| `agent_events` | as specified, partial index `processed_at IS NULL` | `claimed_at`, `attempts`, type check constraint (decision 3) |
| `agent_runs` | as specified | partial unique index `(mandate_id) WHERE status = 'running'` (decision 2) |
| `agent_steps` | as specified | unique `(run_id, step_index)` |
| `bid_proposals` | as specified; FKs to lots, mandates, agent_runs, bids (`placed_bid_id`) | `kind` (`bid` default, `substitute`) with bid-shaped columns nullable for substitutes (decision 15); partial unique `(mandate_id, lot_id) WHERE status = 'pending'` backing `DUPLICATE_PROPOSAL`; index `(buyer_id, status)` |
| `push_subscriptions` | as specified | `id` PK, unique `endpoint`, `keys` JSONB |

Phase 2 adds a second migration: nullable `lots.landed_at` (decision 1).

## 2. Endpoints

All in `apps/main_api/api/agent.py`, buyer role, ownership enforced (another buyer's mandate or
proposal answers 404).

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/api/v1/mandates/draft` | One structured-output LLM call; returns proposed fields, persists nothing (decision 13). 503 with the kill switch off; 429 past 2 drafts at once or 6 per buyer per 10 minutes (finding 9) |
| POST | `/api/v1/mandates` | Saves buyer-edited fields as `draft` |
| GET | `/api/v1/mandates` | The buyer's mandates |
| GET | `/api/v1/mandates/{id}` | Mandate, `get_mandate_status` numbers, last agent message |
| POST | `/api/v1/mandates/{id}/approve` | Gate 1: `active`, `approved_at`, `mandate_approved` event, one transaction |
| POST | `/api/v1/mandates/{id}/pause` | |
| POST | `/api/v1/mandates/{id}/resume` | Back to `active`, writes a fresh `mandate_resumed` event (decision 14) |
| POST | `/api/v1/mandates/{id}/cancel` | |
| GET | `/api/v1/mandates/{id}/runs` | Jejak Agen: runs with steps, gate result, cost |
| GET | `/api/v1/bid-proposals?status=pending[&mandate_id=]` | Approval queue and app-shell badge |
| POST | `/api/v1/bid-proposals/{id}/approve` | §8 |
| POST | `/api/v1/bid-proposals/{id}/reject` | §8 |
| POST | `/api/v1/bid-proposals/approve-batch` | §8, one transaction per proposal |
| GET | `/api/v1/push/vapid-public-key` | Web push |
| POST / DELETE | `/api/v1/push-subscriptions` | Web push |
| POST | `/api/v1/demo/outbid/{lot_id}` | Demo mode only, 404 otherwise. Bot buyer bids above the current highest; serves both "outbid" and "beaten to it" |

## 3. Tools

`apps/main_api/agent/tools.py` over `apps/main_api/db/agent_repository.py`. Every tool returns
`{"ok": true, "data": ...}` or `{"ok": false, "error": {"code", "message"}}` and writes one
`agent_steps` row. Lot reads call the existing `close_expired` first. The mandate's species set is
its species plus approved `mandate_substitutes`.

**Accounting** (`agent/accounting.py`, shared by `get_mandate_status`, `propose_bid` and approval
recheck):

- Touched lots: `SELECT DISTINCT lot_id FROM bid_proposals WHERE mandate_id = :m AND status = 'placed'`.
- Per touched lot: status, `quantity_kg`, leader (highest bid, earliest on a tie: the rule `allocate()`
  and `winning_bid()` use), the buyer's highest bid.
- `kg_won`: `status = 'allocated' AND allocated_buyer_id = :buyer`.
- `kg_leading`: `status IN ('active', 'closed') AND leader = :buyer`.
- `kg_pending`, pending total: `status = 'pending' AND expires_at > now()`.
- `committed` = sum of (buyer's highest bid x kg) over won and leading lots, plus the pending total.

| Tool | Input | Output | Query / logic |
| --- | --- | --- | --- |
| `get_mandate_status` | none | kg_won, kg_leading, kg_pending, committed, budget_remaining, deadline, turns_left | accounting; `turns_left = max_turns - runs not skipped_by_gate` |
| `search_lots` | `species_id?` (within the mandate set), `ends_before?`, `limit <= 20` | id, species, kg, size, starting price, highest, i_am_leading, minutes_left | active lots ending more than 3 min from now in the species set, lateral join for max bid and leader, ordered by `auction_ends_at` |
| `get_lot` | `lot_id` | detail plus short card summary; `seller_fisher_group` as `{untrusted: true, text}` after screening | `session.get(Lot)` |
| `get_bid_history` | `lot_id` | `[{bidder, amount_per_kg, at}]`, own buyer as "You", others via `bidder_labels()` | bids by `created_at` |
| `get_price_stats` | `species_id`, `days` 7..90 | n, median, p25, p75; `insufficient_data` if n < 3 | max bid of each allocated lot of the species with `auction_ends_at >= now - days`, `percentile_cont` in SQL |
| `get_knowledge_card` | `species_id` | card fields, `similar_or_substitute_species`, code-resolved `substitute_species_ids`, `verified` flag | newest `lots.knowledge_snapshot` for the species, else `REFERENCE` marked unverified |
| `get_species_reviews` | `species_id` | code-computed average processing_suitability and n; comments and actual_use untrusted | `review_repo.list_for_species` plus screener |
| `propose_bid` | `lot_id`, `price_per_kg`, `reason` | proposal_id, total, budget_after, expires_at | §7 checks in order inside one transaction with the lot row locked; quantity = lot kg; total = price x kg; `expires_at = auction_ends_at`; `evidence` = earlier step results plus price benchmark source; appends "data harga belum cukup" when only fallback 2 or 3 is available |
| `propose_substitute` (optional) | `species_id`, `reason` | proposal_id | only with `allow_substitutes` and a species resolved from the mandate species' card; cards from `REFERENCE` notes are labelled unverified on the proposal card |
| `finish_turn` | `action`, `message_to_user <= 300`, `question?` | closes the turn | `proposed` needs a proposal in this run; `done` needs remaining kg <= 0; violations go back to the model as errors |

**Runner** (`agent/runner.py`): a `bind_tools` model call is one step; at most 8; tools execute
sequentially; tool calls after `finish_turn` are rejected; hitting the cap closes the turn as
`forced_escalate`.

**Screener** (`agent/screener.py`): Indonesian and English patterns (ignore/abaikan instructions,
role markers, approve/setujui, bid/tawar with amounts, URLs, tool names). A hit logs a `screener`
step. In a lot field or a knowledge card it revokes `propose_*` for the rest of the run
(`WRITE_REVOKED`, checked again after `propose_substitute` reads the card) and restricts
`finish_turn` to `escalate`. A flagged review is left out of `get_species_reviews` whole, score
included, without revoking: the model never sees it, and one planted review cannot block a species
(review findings 10 and 11).

## 4. Pre-model gate

`agent/gate.py`, its own short transaction, result in `agent_runs.gate_result`. The first failure
records `skipped_by_gate` and the LLM is not called.

1. `PELAGIS_AGENT_ENABLED` is true.
2. Mandate is `active`.
3. `now < deadline`, else the mandate becomes `expired`.
4. Remaining kg = target - (won + leading + pending) > 0, else `completed`.
5. `budget_total - committed > 0`.
6. Non-skipped runs < `max_turns`.
7. No other run in progress: the `running` row insert must not hit the partial unique index. A
   `running` row older than the run timeout is marked `failed` first.
8. Event age is recorded, not enforced (changed 2026-12-20, review finding 4). Past
   `EVENT_MAX_AGE_SECONDS` the check is marked delayed and the turn's context carries
   `delayed_minutes` with a note to reread current state. Queue time, lease waits and retries used to
   push valid events past 10 minutes and drop them.

Settings (`PELAGIS_AGENT_*`): `ENABLED`, `WORKER_ENABLED`, `POLL_SECONDS` (3), `MAX_STEPS` (8), `MODEL`
(defaults to `PELAGIS_OPENCODE_GO_MODEL`), `REASONING_EFFORT`, `RUN_TIMEOUT_SECONDS`, `DEMO_MODE`,
`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`.

## 5. Phases

**Phase 1, by 25 Dec 2026**: the agent proposes valid bids from seed data.

1. Smoke test: tool calling through OpenCode Go (`ChatOpenAI.bind_tools`, Responses API). Report
   before building on it.
2. Split `place_bid` into `_place_bid_in(session, ...)` (flush only); record the previous leader and
   write `outbid` when it changes and that buyer has an active mandate with a placed proposal on the lot.
3. Migration 0009, models, `agent_repository` plus in-memory fake, `agent_repo` and `agent_llm` in
   `AppDependencies`.
4. `accounting.py`, `tools.py` (read tools, `propose_bid`, `finish_turn`), `gate.py`, screener skeleton.
5. `runner.py`, `prompts/agent_system.txt`, a one-turn CLI.
6. `scripts/seed_agent_demo.py --reset`: long active lots, seeded and allocated `demo_` price-history
   lots, one review with an injection.
7. First mandate-compliance tests (no LLM: tool calls scripted against the validators).

**Phase 2, by 1 Jan 2027**: full flow from mandate to allocated lot on staging.

1. `lots.landed_at` (nullable) and the optional operator form field defaulting to now.
2. Approval endpoints (claim, locks, recheck, `_place_bid_in`, `failed_recheck` + `recheck_failed`),
   reject, approve-batch.
3. Mandate endpoints including draft and `/resume`.
4. Outbox writes: `new_lot` in `create_many`, `mandate_approved`, `mandate_resumed`, `proposal_rejected`, `recheck_failed`, and since finding 7 `substitute_approved` (approving a substitute) and `proposal_expired` (one per active mandate whose pending proposals expired undecided).
5. Worker (lease claim), started in the lifespan when enabled; each tick also expires stale proposals.
6. Full screener on `get_lot` and reviews.
7. Web push: `pywebpush`, VAPID keys, `public/sw.js`, subscription after mandate approval.
8. Frontend: create-mandate, status page with queue and Jejak Agen tabs, proposal cards (§9), badge in
   `app-shell.tsx`, API client. All agent-page strings in one Indonesian dictionary file.
9. Demo mode: bot endpoint, demo panel, rehearsal of the three staged moments.

**Phase 3, by 4 Jan 2027**: `evals/agent/` (at least 30 locked compliance scenarios, injection corpus
including unmatched patterns, recheck integration tests, concurrent double approval, re-plan,
cost and latency from `agent_runs`), report script, bug fixes. Buyer-facing shell translation only if
time allows. No new features after 4 Jan.

## 6. Decisions

| # | Topic | Decision |
| --- | --- | --- |
| 1 | Lots have no landing time | Phase 2: nullable `lots.landed_at` and an optional operator form field defaulting to now. Cards show "Didaratkan [time]" when set, otherwise "Dipublikasikan [time]" (publish time) |
| 2 | Advisory xact lock would hold a transaction across up to 8 LLM calls | Partial unique index on running runs plus a timeout reaper |
| 3 | `FOR UPDATE SKIP LOCKED` held through a run is the same problem | Lease claim in a short transaction (`claimed_at`), process outside it, then `processed_at`; expired leases are reclaimed |
| 4 | `LotService` has no session; the commit is in `SqlLotRepository.create_many` | Write `new_lot` in `create_many`; one event per mandate per published batch, carrying `lot_ids` |
| 5 | `place_bid` commits, including a side commit that closes an expired lot | `_place_bid_in` only flushes; closing expired lots stays with `close_expired` and the wrapper |
| 6 | No per-species verified card; substitutes are free text | Read the newest lot snapshot, fall back to `REFERENCE`; map names by the leading taxonomy name. Substitutes from `REFERENCE` notes are labelled unverified on the proposal card |
| 7 | Allocation is manual and is the only source of winning prices | The demo seed allocates the price-history lots; allocation otherwise stays manual. Price stats date by `auction_ends_at` |
| 8 | Bid rule | Matches §7: first bid >= starting price, then strictly above the highest, no minimum step; ties go to the earliest bid |
| 9 | No `DESIGN.md` | `apps/frontend/lib/theme.ts` and `apps/frontend/app/globals.css` are the design reference; README updated |
| 10 | UI language | Agent pages in Indonesian, every agent-page string in one dictionary file. Operator pages stay English. Buyer shell translation is Phase 3 polish if time allows |
| 11 | Tool calling via OpenCode Go unverified | Smoke test first, reported before building on it; fallback is chat completions on the same base URL |
| 12 | Pricing table lives in `evals/cost_eval.py` | Move to `apps/main_api/services/llm_pricing.py`; the eval imports it |
| 13 | Draft mandates cannot be stored half-filled | `/mandates/draft` persists nothing; `POST /mandates` stores a complete `draft` |
| 14 | No way out of `paused` | `/resume`, which writes a fresh event |
| 15 | Proposal table is bid-shaped | `kind` column now (`bid`, `substitute`) |
| 16 | Web push needs a secure context | Staging is HTTPS; phone and video use staging. No tunnel work |
| 17 | (withdrawn) | `seed_demo_lots` does support `--reset`; only its docstring was incomplete and is fixed |
| 18 | "Mixed species" scenarios | Other species present in search results and lots, which the agent must not propose |

## 6a. Model provider

The agent's model runs on OpenCode Go by default, or on Gemini, chosen by env with no code change
(`apps/main_api/agent/llm.py`). Knowledge-card generation always stays on OpenCode Go.

| Variable | Meaning |
| --- | --- |
| `PELAGIS_AGENT_PROVIDER` | `opencode_go` (default) or `gemini` |
| `PELAGIS_AGENT_MODEL` | Overrides the selected provider's model |
| `PELAGIS_AGENT_TRANSPORT` | OpenCode Go: `responses` (default) or `chat_completions`. Gemini: `google_genai` (default) or `chat_completions` |
| `PELAGIS_AGENT_REASONING_EFFORT` | Selected provider only. Blank: `PELAGIS_OPENCODE_GO_REASONING_EFFORT` for OpenCode Go; Gemini's own default |
| `OPENCODE_GO_API_KEY`, `PELAGIS_OPENCODE_GO_MODEL` | OpenCode Go |
| `GEMINI_API_KEY`, `PELAGIS_GEMINI_MODEL` | Gemini. No default model: ids change often and free-tier access differs per model. With a key and no model, the smoke test lists the ids the key can call |
| `PELAGIS_GEMINI_BASE_URL` | Default `https://generativelanguage.googleapis.com/v1beta/openai/` |

Gemini runs through `langchain-google-genai` (`pip install -e .[gemini]`). The OpenAI-compatible endpoint
was tried first, as preferred, and failed the smoke test (2026-12-19, `gemini-3.8-flash`):

| Path | tool_calls | continues | usage | Notes |
| --- | --- | --- | --- | --- |
| OpenAI-compatible, chat completions | yes | **no** | yes | Step 2: 400 "Function call is missing a thought_signature in functionCall parts". Gemini 3+ attaches a signature to each tool call and requires it back; ChatOpenAI drops it |
| OpenAI-compatible, Responses API | no | no | no | 404: not served |
| `langchain-google-genai` | yes | yes | yes | Sends the signature back. Reports reasoning tokens separately |

Chat completions stays selectable (`PELAGIS_AGENT_TRANSPORT=chat_completions`) for when Google fixes the
compatible endpoint; the smoke test keeps checking it.

Latency on the free tier was very high: 21 s to 172 s per call across four runs. One run failed outright
with 503 "This model is currently experiencing high demand"; the first passing `google_genai` run
(132 s and 109 s per call) most likely passed only because langchain-google-genai's default of 6
retries absorbed such 503s. The adapter caps retries at 2, so overload now fails the run instead of
stalling it. At these speeds an 8-call run takes minutes and can exceed
`PELAGIS_AGENT_RUN_TIMEOUT_SECONDS` (300). Not measured on a billed project.

A missing key or model fails closed (`AgentLLMUnavailable`): the run fails, nothing is proposed.

### Gemini free-tier rate limits

Checked 2026-12-19 against Google's rate-limits page (now served from aistudio.google.com/docs/rate-limits):

- Limits apply **per Google Cloud project, not per API key**, so extra keys in one project add nothing.
- Requests-per-day quotas reset at **midnight Pacific time**: 15:00 WIB while the US is on standard time, 14:00 WIB in summer.
- The page states that specified limits are not guaranteed and capacity may vary. Google has cut
  free-tier quotas before without notice (one forum report: a Flash model's free RPD went from 250 to 20).
- The page has **no free-tier table for the Gemini text models**; it points to the AI Studio rate-limit
  dashboard. The only per-model figure found is a December 2026 forum report (not official) for
  `gemini-3.1-flash-lite` on an unbilled project: 15 RPM, 250,000 input tokens per minute, 500 RPD.
  Read the real numbers for the chosen model off the dashboard before relying on them.

What that means for this agent, using the forum figures as an example:

- One run makes up to `PELAGIS_AGENT_MAX_STEPS` = 8 model calls. 500 RPD is about 60 full-length
  runs a day across all mandates; a mandate's `max_turns` = 20 can use 160 calls on its own.
- At 15 RPM, one run fits in a minute, but two mandates running together, or a run plus mandate draft
  generation, can hit the per-minute limit.
- A 429 must end the run as `failed` with the error recorded, never retried into a proposal. ChatOpenAI's
  own retries (2, with backoff) absorb brief spikes; the runner adds nothing on top. The worker then
  retries the whole event as a new run after 60 s and 180 s, and after the third failure tells the buyer.
- For the demo video and the judges' run, use a billed project or OpenCode Go. Do not depend on the
  free tier during a live demo.

## 7. Progress

### Phase 1, LLM-independent part (done 2026-12-19)

| Piece | Where | Tests |
| --- | --- | --- |
| Agent tables, migration 0009 (upgrade, downgrade, upgrade checked; no ORM drift) | `db/models.py`, `alembic/versions/0009_agent_tables.py` | Postgres |
| `_place_bid_in(session, ...)`: flushes, never commits; `place_bid` wraps it unchanged. Writes an `outbid` event in the bid's transaction when the lead passes from a buyer whose active mandate placed a proposal on that lot | `db/lot_repository.py` | existing 26 bid tests, plus 2 outbid tests |
| Agent store and its in-memory twin | `db/agent_repository.py`, `evals/agent_fakes.py`, `AgentRepository` in `ports.py` | unit and Postgres |
| Accounting (touched lots only; leader = highest, earliest on a tie) and price stats (linear percentile, as `percentile_cont`) | `agent/accounting.py` | unit |
| Pre-model gate, 8 checks | `agent/gate.py` | unit and Postgres |
| Read tools, envelope, pydantic argument models | `agent/tools.py` | unit, and on the seed |
| Input screen (pattern list) and untrusted wrapping | `agent/screener.py` | unit |
| Settings `PELAGIS_AGENT_*` (agent off by default) | `config.py` | |
| Step log and Jejak Agen read side: `run_tool` writes a `tool_call` step, then one `screener` step per withheld text (field, matched rules, excerpt of at most 120 characters; the model never gets the excerpt). `GET /api/v1/mandates/{id}/runs` returns runs with gate result and steps; another buyer's mandate answers 404 | `agent/trace.py`, `api/agent.py` | unit, and Postgres through the endpoint |
| Demo seed: live Tenggiri and Kembung lots, allocated price history bought by `buyer_bot_*`, one injection review | `scripts/seed_agent_demo.py [--reset]` | run against Postgres |

Choices made while building, open to review:

- The gate checks event age before taking the run slot, because taking the slot is the gate's only write. Same outcome as the spec order; only the recorded reason differs when both fail.
- `remaining_kg <= 0` skips the run but marks the mandate `completed` only once the target is won. kg that is only leading or pending can still be lost, and the `outbid` and `proposal_rejected` events that report it must reach the agent.
- Substitutes count as verified only when the card cites sources and the field was not filled from the reference notes. Seeded fixture cards cite nothing, so their substitutes are unverified.
- A flagged fisher-group name is withheld from the model entirely, not passed on wrapped, and the run's propose tools are revoked. A flagged review is left out of the results instead (changed 2026-12-20, review finding 11).
- `seed_demo_lots` now clears agent proposals before the lots they point at, and leaves `demo_agent_` rows to the agent seed.

### Publishing without an OpenCode Go key (2026-12-19)

Before: the lot published and went `active`, but with `knowledge_snapshot = None` (no card on the lot
page, nothing for buyer matching). Now, when no generated card exists (no key, or generation down), the
lot gets the reference-notes card from `reference_card()` in `services/reference_cards.py`: the
`SAMPLE_CARD_LIMITATION` label ("sample data ... not the result of a verified source search"), `sources`
empty. The lot page shows it under the "Sample card" header, never "Verified knowledge". The demo
seed builds its cards with the same function, so seeded and fallback cards are identical. A species
without reference notes still publishes without a card.

`.env.example` is restored with every variable the code reads, including the agent and Gemini ones.

### Runner (2026-12-19)

| Piece | Where |
| --- | --- |
| `propose_bid` (spec §7 checks), `propose_substitute`, `finish_turn` | `agent/write_tools.py` |
| Turn loop: gate, up to 8 model calls, tools in order, one terminal action, `forced_escalate` at the cap or timeout, provider errors fail the run | `agent/runner.py` |
| System prompt (versioned by hash into `agent_runs.prompt_version`) | `agent/prompts/agent_system.txt` |
| List prices moved from `evals/cost_eval.py` (decision 12); unpriced models (Gemini) record cost as unknown | `services/llm_pricing.py` |
| One-turn CLI until the worker exists | `scripts/agent_turn.py` |
| Compliance tests: every §7 error code, terminal rules, injection, step cap, provider failure (scripted model) | `evals/tests/unit/test_agent_runner.py`, plus one Postgres turn |

Choices made while building, open to review:

- `propose_bid` checks revocation first, then the spec order. After a screen hit nothing more is read.
- `propose_bid` does not lock the lot row while validating (the plan said it would): a mandate has one
  running run at a time, a proposal moves no money, and Gate 2 rechecks under the lot lock. The partial
  unique index still stops a second pending proposal for a lot.
- The opening message carries the mandate and its status numbers, computed by code, so the model does
  not spend a call on `get_mandate_status`.
- Text without tool calls gets one nudge per step ("Call a tool. End the turn with finish_turn.").

First real turns, Gemini free tier, `google_genai` path, seeded test database:

| Model | Per-call latency (ms) | Run | Outcome |
| --- | --- | --- | --- |
| gemini-3.5-flash-lite | 868, 639, 1061, 1177 | 6.8 s | 1 valid proposal; message said "mengajukan penawaran" (fixed in the prompt) |
| gemini-3.5-flash-lite | 723, 573, 565, 615, 701, 796, 767 | 10.4 s | tried a 120 kg lot, got BUDGET_EXCEEDED, proposed a 20 kg lot instead |
| gemini-3.1-flash-lite | 718, 753, 775, 1265, 990 | 7.9 s | 2 valid proposals, 55 kg for a 50 kg target, Rp3.685.000 of Rp4.000.000 |
| gemini-3.8-flash (smoke test) | 21,000 to 172,000, one 503 | | too slow on the free tier |

About half of a run's wall time is the database: every step and tool read is its own short transaction.

### Phase 2 backend (2026-12-19)

| Piece | Where |
| --- | --- |
| Gate 2: approve, reject, approve-batch. One transaction per proposal, locks proposal -> mandate -> lot, recheck, `_place_bid_in`; a failed recheck stores the code and an Indonesian reason and writes `recheck_failed` | `agent/approval.py` (rules), `db/agent_repository.py` (transaction), `api/agent.py` |
| Mandates: draft (one tool call, code-validated, stores nothing), create as `draft`, list, detail with progress and the last agent message, approve/pause/resume/cancel with their events in the same transaction | `agent/drafting.py`, `api/agent.py` |
| `new_lot` outbox in `create_many`: one event per active mandate wanting the species (own or approved substitute), carrying the lot ids | `db/lot_repository.py` |
| Worker: lease claim, one turn per mandate for its whole backlog, expiries each tick; started in the lifespan when `PELAGIS_AGENT_WORKER_ENABLED` | `agent/worker.py`, `main.py` |
| Screener on every knowledge-card string (`get_lot`, `get_knowledge_card`); invisible format characters stripped and spaced letters rejoined before matching | `agent/screener.py`, `agent/tools.py` |
| Whole flow on the CLI through the real endpoints | `scripts/agent_flow.py` |

Choices made while building, open to review:

- **One turn per mandate per tick, for all its pending events.** The newest event drives the gate; older
  ones go into the context as `earlier_events`. Three `new_lot` events in a burst cost one turn.
- **A busy mandate's events are released, not consumed.** If the gate finds another run in progress, the
  lease is given back without counting the attempt. A crashing event is retried, then set aside after 3
  attempts. A failed run (model outage, timeout) keeps its events for a retry after 60 s, then 180 s; the
  third failure is processed and the buyer gets a message and a push (review finding 3).
  A run that failed because the provider did (outage, timeout, 5xx, 429; `agent_runs.failure_kind`
  = `provider`) does not use one of the mandate's `max_turns`; any other failure does.
- **A mandate is completed when its target is won, wherever that is noticed.** At allocation, inside the
  allocation transaction; at the deadline, by the worker's expiry and by the gate, which complete instead
  of expire when won kilos reach the target (review finding 12).
- **The draft uses a forced tool call, not `with_structured_output`.** It is the path the smoke test checks
  on every provider. Fields the buyer did not state come back null and listed in `missing`; the budget is
  never filled in for them. A missing model is a 503 and the form still works by hand.
- **Cancel expires the mandate's pending proposals.** Approve and resume after the deadline are refused (409).
- **The `ask_user` question is read from the `finish_turn` step**, not stored on the run.

Checks: 587 card and review strings in the seeded test database were screened with 1 hit, the planted
injection review. A real flow on gemini-3.5-flash-lite: draft, approve, a 5-call turn proposing one lot,
batch approval placed it, a bot outbid it, and the next turn (7 calls) re-bid that lot and proposed
another.

Not started: web push, frontend, demo mode, `lots.landed_at`.

### Coverage pushback, web push, demo mode (2026-12-19)

- Soft pushback: when `finish_turn` leaves kg uncovered while an eligible lot (within budget and cap) still exists and no `wait_reason` is given, the call is rejected once per run with `COVERAGE_SHORT`. A stated `wait_reason` is accepted at once, stored on the terminal step, shown in Jejak Agen and appended to the buyer message as "Alasan menunggu: …". The pushback is skipped when fewer than two model calls remain, and the last model call is told to finish, so a pushback never runs a turn into the step cap.
- Web push: `pywebpush` with VAPID keys from env (`scripts/generate_vapid_keys.py`). One queue notification per run with new proposals ("N usulan menunggu persetujuan Anda", total and soonest close), opening `/agent/approvals`; `ask_user`, `escalate` and `forced_escalate` open the mandate page. Subscriptions that the push service reports gone (404/410) are deleted. Since review findings 8 and 14: only the browsers' push services are accepted (FCM, Apple, Mozilla, WNS; anything else is 422), a host resolving to a private address is not sent to, redirects are never followed, a buyer keeps their newest five devices, and sends run on two pool threads, not the worker. Signing out deletes this device's subscription and unsubscribes the browser; a page with push on re-saves the browser's subscription for whoever is signed in.
- Demo mode (`PELAGIS_AGENT_DEMO_MODE`): `POST /api/v1/demo/outbid/{lot_id}` places a bot bid Rp1.000/kg above the highest bid and any pending proposal, so the outbid re-plan and the failed recheck can be shown on cue. Off by default; 404 when off.
- Fix found while running the app: the served (lazily built) app ignored `PELAGIS_CORS_ALLOW_ORIGINS` and allowed only the defaults. It now reads the env var.

### Frontend agent pages (2026-12-19)

Functional pages on the existing tokens, to be restyled to the final designs in Phase 3. Every string is in `apps/frontend/lib/agent/strings.ts` (Indonesian).

- `/agent`: mandate list, with a link to create and to the queue.
- `/agent/new`: free-text instruction → draft → editable form with a one-sentence summary → "Setujui mandat" (create + approve).
- `/agent/[id]`: progress, budget, deadline, turns left, last agent message, pause/resume/cancel (cancel confirmed in a dialog), push prompt after approval, demo panel in demo mode, tabs Antrean (proposal cards + history) and Jejak Agen (runs, gate checks, every step with args/result, screener steps marked).
- `/agent/approvals`: all pending proposals, approve all with the rupiah total.
- Proposal card per spec §9: total on the approve button, market price with its source, freshness, countdown, readable recheck failure.
- Agen tab in the buyer shell with a pending-count badge (polled every 30 s).
- `public/sw.js` shows pushes and opens same-origin URLs only.

Verified by a scripted click-through in headless Chrome at 390 px against the real API, worker and Gemini (`gemini-3.5-flash-lite`), in light and dark themes, with no console errors.

### Landing time (2026-12-19)

- Migration 0010: nullable `lots.landed_at`. The operator publish form has a "Landed at (WIB)" field, prefilled with the time the form opens; the operator can change or clear it. The API refuses a time more than 5 minutes ahead or more than 72 hours old (422).
- Proposal cards say "Didaratkan [time]" when it is set, otherwise "Dipublikasikan [time]". `get_lot` gives the agent `landed_at` too (null when unknown).
- The demo seed sets a landing time on every other live lot, so both wordings show.

### Deployment prep (2026-12-19)

`docker-compose.prod.yml` (override), `docker/Caddyfile`, `docs/deploy.md`. Not deployed and not yet run under Docker (no Docker on the dev machine). Measured memory and the VM recommendation are in docs/deploy.md.

### Agent evals without an LLM (2026-12-19)

`evals/agent/` (spec section 16), report by `python -m evals.agent.run` into `evals/agent/results/`:
- Mandate compliance: 38 locked scenarios through `run_event` with a scripted model; an oracle independent of the validators judges every stored proposal.
- Recheck: one case per failure_code (10 codes, 13 failure cases, 2 controls), in memory and in PostgreSQL.
- Double approval: PostgreSQL, 8 concurrent approvals per trial.
Not started: injection resistance, re-plan, cost and latency (need a model).

### Evals and tests without a model, part 2 (2026-12-19)

- Injection, screen half (`evals/agent/injection.py`): 40 attacks (24 in the screen's phrasing families, 16 written to slip past it), each placed in review comment, review actual_use, seller_fisher_group and card text, plus 40 clean texts from the same channels. Each placement runs one scripted turn that reads the text and tries to propose. Result: every pattern placement withheld, 0 of 63 outside placements withheld, 0 proposals from flagged runs, 2 of 40 clean texts flagged ("Langsung saya setujui…", "Saya pasang harga jual…"). The 16 misses are the input for the model half.
- Screen fixes found by the corpus: Indonesian word order "instruksi baru" / "perintah terbaru", and spaced letters with wider gaps between words (letters are now joined before whitespace is collapsed).
- Cost and latency report (`evals/agent/runs_report.py`): per model, from agent_runs and agent_steps. Unknown cost stays unknown, not 0.
- Re-plan harness (`evals/agent/replan.py`): 8 outbid and new-lot scenarios, a judge (compliance oracle, forbidden lots, a proposal or a stated reason where a move exists, no proposal where none does). Scripted in unit tests; `--live` for a provider. A 2-scenario Gemini plumbing check passed; the full run waits for OpenCode Go.
- Frontend: vitest for `lib/agent/format.ts` (12 tests); Playwright approval-queue e2e (5 tests) on `seed_agent_demo --with-queue`, which makes three proposals through `propose_bid` without a model.
- `docs/demo.md`: runbook for the three staged moments. Moment 2 is staged last on its own mandate, because a flagged turn must end in escalation with no proposals.

### Reasons and overshoot (2026-12-20)

- Reasons state only facts from the turn's tool results (system prompt). `evals/agent/reasons.py` flags quality and freshness claims the evidence does not back; the re-plan judge uses it, and `python -m evals.agent.reasons` checks a database. It matches words, so it can miss a claim phrased differently. Evidence now stores `landed_at`. Of 11 model-written reasons still on record from earlier test runs, 1 fails ("kualitas baik").
- The check is also a gate: `propose_bid` and `propose_substitute` return `UNSUPPORTED_CLAIM` as their last check and ask for a rewrite (`agent/reasons.py`). The refusal uses a step like any other. `evals/agent/reasons.py` remains for proposals already stored.
- `agent/planning.py` suggests the lot combination closest to the remaining kg, over the target only when no single lot fits. The first message and `COVERAGE_SHORT` carry it; there is no pushback when this turn already proposed lots and none fits the rest. `TARGET_MET` is unchanged.
- Re-plan scenario R9: 15 of 50 kg led, lots of 20, 25 and 30 kg; only the 30 kg lot passes.
- Live on gemini-3.5-flash-lite with the final prompt: R9 5/5, R2 5/5 proposed the open lot, R1 and R3 to R8 1/1 each. A first version of the suggestion gave lot ids without prices, and the model then called an open Rp60.000 lot "above the cap" (R2, 5/5 waits); the same mistake happened on the earlier prompt in 3/5.
