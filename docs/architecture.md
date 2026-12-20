# Architecture and onboarding

A practical map of this repo for an engineer who knows what Pelagis does but has not seen the code.
Paths are relative to the repository root. Commands use `$PY` for the venv interpreter
(`.venv/Scripts/python.exe` on Windows, `.venv/bin/python` elsewhere), as the README does.

## 1. Repo map

| Folder | What lives there | Key files |
| --- | --- | --- |
| `apps/main_api/` | FastAPI backend: auth, fish identification, knowledge cards, lots and auctions, the buying agent | `main.py` (app factory, routers, worker start), `config.py` (all settings), `api/` (routes), `services/` (business logic), `db/` (models and repositories), `agent/` |
| `apps/cv_service/` | Species classifier service, called by the API over HTTP | `main.py` (`/predict`, `/health`), `runtime.py` (model loading), `fish_gate.py` (rejects photos that are not fish) |
| `apps/frontend/` | Next.js app for operators and buyers | `app/(app)/` (signed-in pages), `components/`, `lib/api/` (typed API client, `schema.d.ts` generated from OpenAPI), `lib/agent/` (agent page helpers and Indonesian strings) |
| `apps/common/`, `apps/contracts.py` | Code shared by the API and the CV service | `contracts.py` (the CV prediction envelope) |
| `alembic/` | Database migrations, numbered `0001` to `0012` | `versions/0009_agent_tables.py`, `versions/0012_wake_on_substitute_and_expiry.py` |
| `evals/` | Python tests, the RAG and CV evaluations, and the agent evals | `tests/` (pytest suites), `agent/` (agent evals), `agent_fakes.py` (in-memory agent repository) |
| `evaluation/cv/` | CV training protocol, locked results and figures | `results/`, `artifact/` |
| `scripts/` | Seeding, local run, backup and agent helper scripts | `run_local.sh`, `backup.sh`, `demo_data.py`, `seed_taxonomy.py`, `seed_demo_lots.py`, `seed_agent_demo.py`, `agent_flow.py`, `agent_smoke_test.py`, `generate_vapid_keys.py` |
| `docs/` | Specs, plans and runbooks | see section 8 |
| `docker/` | Container support files | `Caddyfile` (production reverse proxy), `init.sh` |

At the root: `docker-compose.yml` (local stack), `docker-compose.prod.yml` (single-VM production
override), `Dockerfile`, `pyproject.toml`, `.env.example`.

## 2. How the services connect

```mermaid
flowchart LR
    Browser -->|HTTPS| Caddy
    Caddy -->|"/api/v1/*, /health"| API
    Caddy -->|everything else| Frontend["Frontend (Next.js)"]
    Frontend -->|server-side fetches| API
    API -->|"POST /predict"| CV["CV service (classifier + fish gate)"]
    API <-->|SQLAlchemy| PG[("Postgres + pgvector")]
    API -->|LLM calls| LLM["OpenCode Go or Gemini"]
    API -->|web push| Push["Browser push service"]
    subgraph API["API process (apps/main_api)"]
      Routes["FastAPI routes"]
      E5["E5 embeddings (knowledge retrieval)"]
      Worker["Agent worker thread"]
    end
```

- **Caddy** exists only in production (`docker-compose.prod.yml`, `docker/Caddyfile`). Locally the
  browser talks to the frontend and the API on their own ports.
- **The API** holds the E5 embedding model in memory for knowledge-card retrieval, and runs the
  agent worker as a background thread started in `main.py` when `PELAGIS_AGENT_WORKER_ENABLED` is on.
- **The CV service** is a separate FastAPI app. If it is down, identification returns 503 and the
  operator picks the species by hand (`POST /api/v1/fish/manual`).
- **Postgres** is the only store. The agent uses it as an outbox: `agent_events` rows are written in
  the same transaction as the change that caused them, and the worker polls them.

## 3. Request flows

### Operator photographs a fish, the lot is published

1. `components/operator/identify-flow.tsx` (on `app/(app)/operator/page.tsx`) uploads the photo:
   `POST /api/v1/fish/identify` (`api/fish.py`).
2. `services/identification.py` `IdentificationService.identify` stores the image and calls
   `services/cv_client.py`, which posts to the CV service's `/predict`. The fish gate there rejects
   non-fish photos before the classifier runs.
3. The operator confirms the species: `POST /api/v1/fish/verify` → `services/verification.py`. This
   also schedules the knowledge-card job (`services/knowledge.py`).
4. The operator fills in quantity, price, auction window and the optional landing time, then
   publishes: `POST /api/v1/lots` (`api/lots.py`) → `services/lots.py` `LotService.publish`.
5. `db/lot_repository.py` `create_many` saves the lots and, **in the same transaction**,
   `_write_new_lot_events` writes one `new_lot` event per active mandate that wants the species.

### Buyer creates a mandate, the agent proposes

1. `app/(app)/agent/new/page.tsx` (`components/agent/mandate-form.tsx`) sends the free text to
   `POST /api/v1/mandates/draft`. `agent/drafting.py` `draft_mandate` asks the model to extract
   species, kilos, price cap, budget and deadline, and `validate_draft` checks every number.
2. The buyer reviews the draft and saves it (`POST /api/v1/mandates`), then approves it
   (`POST /api/v1/mandates/{id}/approve`). `db/agent_repository.py` `transition_mandate` applies the
   transition table in `agent/records.py` and writes a `mandate_approved` event.
3. The worker (`agent/worker.py` `tick`) leases the event and calls `agent/runner.py` `run_event`.
4. `run_event` runs the gate first (`agent/gate.py`), then the model loop over the tools, recording
   every step (`agent/trace.py`).
5. A valid `propose_bid` call stores a pending proposal. After the run, `agent/push.py` sends a web
   push if the buyer subscribed. The proposal appears in the queue
   (`components/agent/approval-queue.tsx`, `proposal-card.tsx`), polled by the agent pages.

### Buyer approves a proposal

1. `POST /api/v1/bid-proposals/{id}/approve` (`api/agent.py`).
2. `db/agent_repository.py` `approve_proposal` does everything in **one transaction**, locking in a
   fixed order (proposal → mandate → lot) so concurrent approvals cannot deadlock:
   - claims the proposal (a second approval of the same proposal gets 409);
   - recomputes the mandate's budget and coverage (`agent/accounting.py`);
   - `agent/approval.py` `recheck_bid` checks expiry, mandate state, lot state, outbid, cap and budget;
   - `db/lot_repository.py` `_place_bid_in` places the bid inside the same transaction (flush, no commit).
3. If any check fails, the proposal becomes `failed_recheck` with a readable reason, and a
   `recheck_failed` event lets the agent react. No bid is placed.

### Buyer is outbid, the agent re-plans

1. Someone bids higher on a lot. `_place_bid_in` calls `_write_outbid_events`
   (`db/lot_repository.py`), which writes an `outbid` event for each active mandate of the previous
   leader that has a placed proposal on that lot, in the same transaction as the new bid.
2. The worker picks it up, and `run_event` starts a turn with the event in its opening context
   (`_context_message`).
3. The agent reads the lot and price stats again, then either proposes again within the mandate or
   ends with `finish_turn` and a stated reason. A new proposal needs a new approval.

## 4. The agent in one page

The agent **only proposes**. Every bid is placed by the approval endpoint after the buyer says yes.

| Part | File | What it guarantees |
| --- | --- | --- |
| Accounting | `agent/accounting.py` | One computation of budget committed, kilos covered and turns used (`mandate_status`), and price statistics (`price_stats`). Used by the gate, the tools and the approval recheck, so they never disagree |
| Gate | `agent/gate.py` `run_gate` | Before any model call: kill switch, mandate active, deadline, remaining kilos and budget, turn limit, one run at a time. A delayed event still runs; its age is recorded and the model is told to reread current state. A failed gate means no tokens are spent |
| Read tools | `agent/tools.py` `READ_TOOLS` | `get_mandate_status`, `search_lots`, `get_lot`, `get_bid_history`, `get_price_stats`, `get_knowledge_card`, `get_species_reviews`. Text written by other people goes through the screener and is wrapped as untrusted data |
| Write tools | `agent/write_tools.py` `WRITE_TOOLS` | `propose_bid`, `propose_substitute`, `finish_turn`. Validators reject proposals over the cap or budget, below the minimum bid, too close to auction end, duplicates and more, with a code the model sees |
| Screener | `agent/screener.py` | Deterministic pattern check on untrusted text. A hit withholds the text, revokes the write tools for the rest of the turn, and forces the turn to end in an escalation |
| Runner | `agent/runner.py` `run_event` | One turn: gate, context message, model loop with a step cap and timeout, cost and token totals |
| Trace | `agent/trace.py` | Every model call, tool call and screener hit is stored as an `agent_steps` row. The Jejak Agen tab reads these |
| Worker | `agent/worker.py` | Polls `agent_events`, expires stale proposals and mandates, leases events with `SKIP LOCKED`, runs one turn per mandate for its whole backlog, retries crashed ticks |
| Approval | `agent/approval.py` + `db/agent_repository.py` | The recheck at approval time, inside the bid transaction (flow above) |
| Push | `agent/push.py` | Web push after a run that left proposals waiting or needs the buyer's attention |
| LLM layer | `agent/llm.py` | Provider selection (`opencode_go` default, `gemini`) from settings |
| Prompt | `agent/prompts/agent_system.txt` | The system prompt |

## 5. Running locally

The README's [Getting started](../README.md#getting-started) is the tested path. Short version:

```bash
python -m venv .venv
"$PY" -m pip install -e .                       # add '.[cv,dev]' and CUDA torch for the CV service
export PELAGIS_DATABASE_URL=postgresql+psycopg://pelagis:pelagis@localhost:55432/pelagis
docker compose up -d db
"$PY" -m alembic upgrade head
"$PY" -m scripts.make_synthetic_taxonomy
"$PY" -m scripts.seed_taxonomy
"$PY" -m uvicorn apps.main_api.main:app --port 8000          # API; creates the landing points
"$PY" -m scripts.demo_data init                               # in a second terminal, with PELAGIS_DEMO_DATA=1 in .env
"$PY" -m uvicorn apps.cv_service.main:app --port 8001        # CV service (needs torch)
cd apps/frontend && pnpm install && pnpm dev --port 3000      # frontend
```

Or start everything with `bash scripts/run_local.sh` (needs the CV stack and Docker).

**Environment.** Copy `.env.example` to `.env`; every variable is listed there with a comment. The
ones that matter most:

| Variable | Why |
| --- | --- |
| `PELAGIS_DATABASE_URL` | No default; everything needs it |
| `NEXT_PUBLIC_API_BASE_URL`, `PELAGIS_CORS_ALLOW_ORIGINS` | Must agree, or the browser cannot reach the API |
| `OPENCODE_GO_API_KEY` | Knowledge cards and the default agent provider |
| `PELAGIS_AGENT_ENABLED`, `PELAGIS_AGENT_WORKER_ENABLED` | Both default to off. The first is the kill switch; the second starts the worker thread |
| `PELAGIS_AGENT_PROVIDER`, `GEMINI_API_KEY`, `PELAGIS_GEMINI_MODEL` | Switch the agent to Gemini |
| `PELAGIS_VAPID_PUBLIC_KEY`, `PELAGIS_VAPID_PRIVATE_KEY` | Web push. Generate with `"$PY" -m scripts.generate_vapid_keys` |
| `PELAGIS_AGENT_DEMO_MODE` | Turns on the bot endpoint (`POST /api/v1/demo/outbid/{lot_id}`) and the demo panel |
| `PELAGIS_DEMO_DATA`, `PELAGIS_DEMO_RESET_AT`, `PELAGIS_DEMO_RESET_TIMEZONE` | The demo logins and lots, created only when on; `POST /api/v1/demo/reset` and the daily reset (`scripts/demo_data.py`) |

**Agent demo data.** `"$PY" -m scripts.seed_agent_demo --reset` seeds live lots, labelled price
history and an injection review. Add `--with-queue` for an approved mandate with three pending
proposals, made without a model. Demo logins: `rian` / `demo` (operator), `dewi` / `demo` (buyer).
The three staged demo moments are in [demo.md](demo.md).

## 6. Tests and evals

The pytest suites live in `evals/tests/` (`unit/`, `integration/`, `e2e/`, `retrieval/`,
`generation/`).

```bash
"$PY" -m pytest evals/tests/unit -q                 # no database, no model
PELAGIS_DATABASE_URL=... "$PY" -m pytest evals/tests/integration -q
```

Integration tests skip unless `PELAGIS_DATABASE_URL` is set. They clean up every row they write, but
point them at a throwaway database, not one you care about. Tests that build `MainSettings` must pass
`_env_file=None` (see the README).

**Frontend tests** are next to the code they cover: `lib/**/*.test.ts` and
`components/**/*.test.tsx` for Vitest (`pnpm test`; component tests need Node 22.22 or newer for
jsdom), and `apps/frontend/e2e/` for Playwright (`pnpm e2e`, against a running stack; see the
README). `pnpm lint` and `pnpm build` cover lint and type checking.

**Agent evals** (`evals/agent/`):

```bash
"$PY" -m evals.agent.run                       # compliance, recheck, double approval, injection screen
"$PY" -m evals.agent.runs_report               # cost and latency from agent_runs (needs the DB URL)
"$PY" -m evals.agent.replan --live             # re-plan scenarios against the configured model
"$PY" -m evals.agent.reasons                   # stored proposal reasons with unbacked quality claims (needs the DB URL)
```

`run`, `runs_report` and `reasons` call no model; `replan --live` does and costs tokens. Reports go to
`evals/agent/results/`. Without `PELAGIS_DATABASE_URL`, `run` uses the in-memory repository and
skips the double-approval test.

## 7. Workflow

- **Branches.** `main` is what gets deployed. `dev` is the integration branch. Each piece of work gets
  an `f/<feature>` branch from `dev`, merged back into `dev` through a pull request. `dev` is merged
  into `main` only to deploy.
- **Commits.** Messages in English, written by the author under their own git identity. No
  generated-by or co-author trailers.
- **Never commit** `.env`, API keys, VAPID private keys, model weights (`ai/results/`,
  `ai/training/`), datasets (`artifacts/`, `evaluation/cv/data/`), uploaded photos (`data/`) or
  caches. `.gitignore` covers these; check `git status` before committing anyway. GitHub rejects
  files over 100 MB.

## 8. Which doc to read for what

| Doc | Read it when |
| --- | --- |
| [README.md](../README.md) | Setting up, running the stack, the RAG and CV evaluations, troubleshooting |
| [agent-spec.md](agent-spec.md) | You need the agent's requirements: what it may do, the approval rules, demo and eval targets (in Indonesian) |
| [agent-plan.md](agent-plan.md) | You want the design decisions and what was built in each phase, with results |
| [deploy.md](deploy.md) | Deploying to a single VM: sizing, HTTPS, volumes, backups |
| [demo.md](demo.md) | Rehearsing or recording the three staged agent moments |
