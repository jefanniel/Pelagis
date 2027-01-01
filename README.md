# Pelagis

**Fish auctions for small buyers, with an AI agent that proposes bids and a person who approves them.**

Built by Giantical Team for Tech League 2026 (Software Development).

## Ringkasan (Bahasa Indonesia)

Pelagis membantu pembeli kecil, seperti katering, warung, dan UMKM olahan ikan, membeli ikan laut
lewat lelang langsung dari tempat pendaratan.

- **Operator** memotret tangkapan. AI mengenali spesiesnya, lalu operator mengonfirmasi atau
  mengoreksi sebelum lot dilelang.
- **Pembeli** menulis kebutuhannya dalam satu kalimat, misalnya *"tenggiri 50 kg, maksimal 85 ribu
  per kilo"*. Agen memantau lot, membandingkan harga, lalu mengusulkan bid beserta alasannya.
- **Keputusan tetap di tangan manusia.** Agen hanya bisa mengusulkan. Bid baru terpasang setelah
  pembeli menyetujuinya, dan semua langkah agen bisa dibaca di **Jejak Agen**.

Coba dengan akun demo `dewi` (pembeli) atau `rian` (operator), kata sandi `demo`. Cara menjalankannya
ada di [Getting started](#getting-started).

Dikembangkan oleh Giantical Team, berlaga di Tech League 2026 sebagai tim Dr. Wexler You're a Platypus.

**Contents:** [Main features](#main-features) · [Tech stack](#tech-stack) ·
[Prerequisites](#prerequisites) · [Environment variables](#environment-variables) ·
[Getting started](#getting-started) · [Usage examples](#usage-examples) ·
[Demo credentials](#demo-credentials) · [License](#license) · [Reference](#reference)

## Main features

**Buyer agent** (pages in Indonesian)

- **Mandate from one sentence.** The buyer states species, kilos, price cap, budget and deadline. A
  model drafts the form; the buyer checks and approves it.
- **Proposals, never bids.** The agent reacts to new lots, being outbid and skipped proposals. Each
  proposal shows the total, the market price and the reason. A bid is placed only when the buyer
  approves it, after the price, budget and lot are checked again.
- **Limits in code.** Price cap, budget, target kilos and turn count are enforced outside the model,
  and a kill switch stops every run.
- **Jejak Agen.** Every gate check, tool call, argument and result is recorded and readable.
- **Prompt-injection screen.** Text written by other users is checked before the model reads it.
- **Web push** when proposals are waiting.

**Auction**

- **Photo to lot.** A DINOv3 classifier suggests one of 11 species, behind a gate that rejects
  photos that are not fish. The operator confirms or corrects it, or names the species by hand.
- **Knowledge cards.** Taste, texture, uses and substitutes, written in Indonesian from retrieved
  sources. A claim its cited source does not support is dropped.
- **Marketplace and bidding** per kilogram, with search, matches for a saved buying profile, and
  reviews from winning buyers.
- **Pelagis QR.** The winner prints a card whose code opens a public page about the fish.

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4 |
| API | Python, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16 with pgvector |
| Agent and cards | LangChain; DeepSeek via an OpenAI-compatible gateway by default (base URL, key and model set in `.env`), with one Gemini `gemini-3.5-flash-lite` retry when a call times out, gets a 5xx or a 429. OpenCode Go (`gpt-6-luna`) stays selectable |
| Retrieval | `intfloat/multilingual-e5-base` embeddings |
| Species identification | PyTorch, DINOv3 ViT-L/16, SigLIP ViT-B/16 as the fish gate |
| Tests | pytest, Vitest with Testing Library, Playwright |
| Deployment | Docker Compose, Caddy |

How the parts connect: [docs/architecture.md](docs/architecture.md).

## Prerequisites

To run everything in Docker: Docker with Docker Compose 2.24 or newer. Nothing else.

To run the API and frontend on your machine:

- Python 3.11 or newer
- Node.js 22.22 or newer and pnpm 10 (the app itself runs on Node 20.9; the component tests need 22)
- Docker, for the database

Optional:

- `PELAGIS_LLM_BASE_URL`, `PELAGIS_LLM_API_KEY` and `PELAGIS_LLM_MODEL` (an OpenAI-compatible gateway), for agent runs, mandate drafts and generated
  cards. Without them you can still sign in, publish, bid, fill in a mandate by hand and approve seeded
  proposals. `GEMINI_API_KEY` adds the fallback.
- The model export, for photo identification. See
  [AI species identification](#ai-species-identification). Without it the operator names the species.

## Environment variables

Copy `.env.example` to `.env`. It lists every application setting with a comment. These matter most:

| Variable | Value in `.env.example` | What it does |
| --- | --- | --- |
| `PELAGIS_DATABASE_URL` | the local compose database | Required. The API does not start without it |
| `PELAGIS_DEMO_DATA` | `0` | **Set to `1` to get the demo logins and lots** |
| `PELAGIS_SESSION_SECRET` | blank | Signs login cookies. Blank: everyone is signed out when the API restarts |
| `PELAGIS_LLM_BASE_URL`, `PELAGIS_LLM_API_KEY`, `PELAGIS_LLM_MODEL` | blank | DeepSeek via an OpenAI-compatible gateway, for the agent, mandate drafts and cards. Check with `python -m scripts.llm_smoke` |
| `PELAGIS_LLM_MAX_COMPLETION_TOKENS` | `8192` | Output cap (reasoning + answer tokens) for the OpenAI-compatible gateway; gateways defaulting to 1024 truncate card JSON. Blank leaves it unset |
| `GEMINI_API_KEY` | blank | Writes and checks the knowledge cards. Also takes a gateway call once when it times out, gets a 5xx or a 429, is busy, or replies empty or cut off |
| `PELAGIS_CARD_PROVIDER` | `gemini` | Cards on `PELAGIS_CARD_GEMINI_MODEL` (`gemini-3.5-flash-lite`); the agent and drafts stay on the gateway. `openai_compatible` puts cards on the gateway, `opencode_go` on OpenCode Go (needs `OPENCODE_GO_API_KEY`) |
| `PELAGIS_LLM_MAX_CONCURRENCY` | `4` | Gateway calls in flight at once; the rest go to Gemini, or wait without a Gemini key. `0`: no limit |
| `PELAGIS_AGENT_REASONING_EFFORT` | `low` | Sent as `reasoning_effort` for agent turns and mandate drafts. Blank: the provider's default |
| `PELAGIS_CARD_PUBLISH_TIMEOUT_SECONDS` | `20` | Per card call while a lot is published, no retries. Past it the lot gets the reference-notes card |
| `PELAGIS_LLM_TIMEOUT_SECONDS` | `25` | Per gateway call. A call still in the gateway's queue after this goes to Gemini |
| `PELAGIS_AGENT_ENABLED` | `0` | The agent's kill switch. `1` allows runs and drafts |
| `PELAGIS_AGENT_WORKER_ENABLED` | `0` | `1` starts the worker that answers auction events |
| `PELAGIS_AGENT_DEMO_MODE` | `0` | `1` adds the rival-bot buttons to the demo panel |
| `PELAGIS_AGENT_PROVIDER` | `openai_compatible` | `opencode_go` needs `OPENCODE_GO_API_KEY`. `gemini` needs `GEMINI_API_KEY`, `PELAGIS_GEMINI_MODEL` and, outside Docker, `pip install -e '.[gemini]'` |
| `PELAGIS_CV_SERVICE_URL` | `http://localhost:8001` | Where the API sends photos |
| `PELAGIS_FRONTEND_PORT`, `PELAGIS_MAIN_API_PORT` | `3000`, `8000` | Ports for Docker and `run_local.sh` |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000` | The API address the browser calls, compiled into the frontend |
| `PELAGIS_CORS_ALLOW_ORIGINS` | port 3000 on localhost | Browser origins the API accepts |
| `PELAGIS_VAPID_PUBLIC_KEY`, `PELAGIS_VAPID_PRIVATE_KEY` | blank | Web push. Generate with `python -m scripts.generate_vapid_keys` |

Production settings (`PELAGIS_DOMAIN`, `PELAGIS_DB_PASSWORD`, `PELAGIS_DEMO_RESET_AT` and others) are
explained in [docs/deploy.md](docs/deploy.md). Never commit `.env`.

## Getting started

```bash
git clone https://github.com/jefanniel/Pelagis.git
cd Pelagis
cp .env.example .env
```

Open `.env` and set `PELAGIS_DEMO_DATA=1`. To run the agent, also set `PELAGIS_LLM_BASE_URL`,
`PELAGIS_LLM_API_KEY`, `PELAGIS_LLM_MODEL`,
`PELAGIS_AGENT_ENABLED=1` and `PELAGIS_AGENT_WORKER_ENABLED=1`.

### Option A: everything in Docker

```bash
docker compose up --build
```

Open **http://localhost:3000**. The first build downloads PyTorch and the embedding model, so it
takes a while. Migrations and demo data run on their own.

### Option B: API and frontend on your machine

Run these from the repository root, in Git Bash on Windows.

**1. Install.** On macOS and Linux, use the second `PY` line instead. Later commands reuse it.

```bash
python -m venv .venv
PY=.venv/Scripts/python.exe   # Windows
# PY=.venv/bin/python         # macOS and Linux
"$PY" -m pip install -e .
```

**2. Create the database.** The species list here is a synthetic stand-in, because the real dataset
is not in git.

```bash
docker compose up -d db
"$PY" -m alembic upgrade head
"$PY" -m scripts.make_synthetic_taxonomy
"$PY" -m scripts.seed_taxonomy
```

**3. Start the API** and leave it running:

```bash
"$PY" -m uvicorn apps.main_api.main:app --port 8000
```

**4. Add the demo lots.** Open a second terminal in the repository root and set `PY` again. Do this
after the API has started: its first start creates the landing points the lots refer to.

```bash
"$PY" -m scripts.demo_data init        # prints "demo data: seeded"
```

**5. Start the frontend** in the same terminal:

```bash
cd apps/frontend
pnpm install
pnpm dev --port 3000
```

Open **http://localhost:3000**. To check the API, open http://localhost:8000/health: it should answer
`{"status":"ok","taxonomy_seeded":true}`. If something fails, see [Troubleshooting](#troubleshooting).

## Usage examples

### In the browser

As the buyer, `dewi`:

1. Open **Agen**, then **Buat mandat baru**, and type
   *Cari tenggiri 50 kg, maksimal 85 ribu per kilo, total paling banyak 4,5 juta, sebelum lusa.*
2. Press **Buat draf**, check the numbers, then **Setujui mandat**. Drafting needs the model; without
   it, fill in the form by hand.
3. With the worker running, proposals appear in **Antrean**. Approve one to place the bid, and open
   **Jejak Agen** to see how the agent got there.
4. Open **Pasar Lelang** to browse lots and bid yourself.

As the operator, `rian`:

1. Open **Kenali ikan**, photograph or upload a fish, confirm the species, and publish a lot.
2. Open **Lot Anda** to close an auction and allocate it to the highest bidder.

To try the approval queue without a model, seed a mandate with three waiting proposals. This replaces
Dewi's existing mandates:

```bash
"$PY" -m scripts.seed_agent_demo --reset --with-queue
# in Docker: docker compose exec api python -m scripts.seed_agent_demo --reset --with-queue
```

[docs/demo.md](docs/demo.md) stages the outbid, failed-recheck and prompt-injection moments.

### Through the API

Interactive docs: http://localhost:8000/docs. Sign in, list the open tenggiri lots, and bid:

```bash
API=http://localhost:8000/api/v1
curl -c dewi.txt -H 'Content-Type: application/json' \
  -d '{"username":"dewi","password":"demo"}' $API/auth/login
curl "$API/lots?species_id=species_tenggiri"
curl -b dewi.txt -H 'Content-Type: application/json' \
  -d '{"amount_per_kg":"70000"}' $API/lots/demo_lot_1/bids
```

Create a mandate. It stays a draft, and the agent does nothing, until
`POST /api/v1/mandates/{id}/approve`:

```bash
curl -b dewi.txt -H 'Content-Type: application/json' -d '{
  "species_id": "species_tenggiri", "target_kg": "50", "max_price_per_kg": "85000",
  "budget_total": "4500000", "deadline": "2027-12-31T23:59:00+07:00"}' $API/mandates
```

Publish a catch as the operator without the photo model, by naming the species:

```bash
curl -c rian.txt -H 'Content-Type: application/json' \
  -d '{"username":"rian","password":"demo"}' $API/auth/login
curl -b rian.txt -F file=@apps/frontend/public/tenggiri.jpeg \
  -F species_id=species_tenggiri $API/fish/manual          # returns a prediction_id
curl -b rian.txt -H 'Content-Type: application/json' -d '{
  "prediction_id": "<prediction_id>", "quantity_kg": "25", "starting_price_per_kg": "60000",
  "size_category": "L", "landing_point_id": "lp_muara_angke", "auction_minutes": 60}' $API/lots
```

## Demo credentials

| Username | Password | Role | What to try |
| --- | --- | --- | --- |
| `dewi` | `demo` | Buyer | Mandates and the agent, marketplace, bidding, buying profile, reviews |
| `rian` | `demo` | Operator | Identify a catch, publish a lot, close and allocate an auction |

Choose one under **Pakai akun demo** on `/account`. They exist only with `PELAGIS_DEMO_DATA=1`.
Anyone can use them, so keep real details out. All demo lots, prices and reviews are synthetic.

On the public demo everything returns to this starting state daily at 03:00 WIB. **Reset demo** in the
demo panel, on any mandate's page, does it straight away.

## License

[MIT](LICENSE). Copyright (c) 2026 Giantical Team.

---

# Reference

Details for developing, evaluating and operating Pelagis. `$PY` is the interpreter chosen in
[Getting started](#getting-started).

| Document | What it covers |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | Repo map, request flows, the agent's parts |
| [docs/deploy.md](docs/deploy.md) | Production on one VM: settings, backups, demo reset |
| [docs/demo.md](docs/demo.md) | Runbook for the staged demo |
| [docs/agent-spec.md](docs/agent-spec.md), [docs/agent-plan.md](docs/agent-plan.md) | The agent's specification (Indonesian) and build plan |
| [evals/README.md](evals/README.md) | The knowledge-card test suite |

## Evaluation results

The recorded runs are in [`evals/results/`](evals/results/) (knowledge cards),
[`evals/agent/results/`](evals/agent/results/) (buyer agent) and
[`evaluation/cv/results/`](evaluation/cv/results/) (species identification). How to rerun them is in
[Evaluate](#evaluate). Headline results:

| Component | Metric | Before | Now |
| --- | --- | --- | --- |
| Species identification | Held-out test split: top-1 / top-3 / macro-F1 (849 images) | not measured | **100% / 100% / 1.000** (ViT-L) |
| Species identification | Validation split: top-1 / top-3 / macro-F1 (847 images) | not measured | **100% / 100% / 1.000** (ViT-L) |
| Species identification | Non-fish images accepted | 100% (ViT-L alone) | **0/24** (SigLIP gate; 95% CI 0–13.8%) |
| Knowledge cards | Claims supported by their evidence | 53% | **100%** (79/79) |
| Knowledge cards | Evidence facts stated on the card | 44.2% | **84–87%** |
| Knowledge cards | Cost per 1,000 cards | $0.90 | **$0.70** |

The ViT-L numbers come from the training run's `final_summary.json`, kept with the weights outside git:
a frozen DINOv3 ViT-L/16 with a linear head, trained on 3,932 images. These are **in-distribution** numbers.
The test split shares its photographing conditions with training: the three Roboflow classes are
always on red cloth. A perfect score there says little about photos taken at a landing site. On 258
real field photos the same ViT-L reached 81.8% (see the history below). The non-fish row is the
zero-shot gate in [Fish gate (zero-shot)](#fish-gate-zero-shot). On a 4-thread laptop CPU, a photo
takes about 2.0 s p50, gate included.

**History: gated ViT-B (weights lost).** The model below shipped earlier. Its export (`fish_head.pt`,
`knn_bank.npy`, ViT-B head) is no longer available, and rebuilding it needs the training dataset, so
these numbers do not describe the running app.

| Metric | Before | Gated ViT-B |
| --- | --- | --- |
| Field-photo accuracy (258 real photos) | 67.1% (ViT-B) / 81.8% (ViT-L MVP) | 86.0% (cross-fitted) |
| Wrong and ≥ 90% confident on field photos | 21.3% | 1.6% |
| Non-fish images accepted | 100% | 0% |
| CPU latency p50 | 896 ms (ViT-L MVP) | 256 ms |

## System at a glance

| Service | Port | Runs on | Responsibility |
| --- | --- | --- | --- |
| Frontend (Next.js 16) | 3000 | Host, Node | Operator flow, marketplace, agent pages, public QR page |
| Main API (FastAPI) | 8000 | Host, Python | Identification, knowledge cards, auctions, and the agent worker thread |
| CV service (FastAPI) | 8001 | Host, Python (CPU or CUDA) | Fish gate (SigLIP) and DINOv3 ViT-L species classification |
| PostgreSQL + pgvector | 55432 | Docker | Species, knowledge chunks and embeddings, predictions |

The browser talks to the Main API directly, so two settings must agree or every request fails:
`NEXT_PUBLIC_API_BASE_URL` (where the frontend sends requests) and `PELAGIS_CORS_ALLOW_ORIGINS`
(which browser origins the API accepts). The API's own default accepts ports 3000 and 3111 on
localhost. An API started directly with uvicorn reads `PELAGIS_CORS_ALLOW_ORIGINS` only from the
environment, not from `.env`; Docker and `run_local.sh` pass it on.

```text
Browser ──HTTP──> Frontend :3000
   │
   └────HTTP────> Main API :8000 ──> CV service :8001 ──> DINOv3 (CPU or CUDA)
                      │
                      ├──> PostgreSQL + pgvector :55432
                      └──> DeepSeek via OpenAI-compatible gateway (cards, agent), Gemini once on failure
```

## API surface

Identification and knowledge:

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness plus `taxonomy_seeded` |
| POST | `/api/v1/fish/identify` | Multipart image upload, returns a prediction and ranked candidates |
| POST | `/api/v1/fish/verify` | Human confirms or corrects the predicted species |
| POST | `/api/v1/fish/manual` | Operator declares the species themselves, used when the CV service is down |
| GET | `/api/v1/predictions/{id}/knowledge` | Grounded knowledge card for a **verified** prediction |

Commerce, buyers, and session:

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/lots` | Publish a verified catch as `lot_count` lots of `quantity_kg` each. Optional `auction_minutes` |
| GET | `/api/v1/lots` | Public list with filters. `mine=1` scopes it to the signed-in operator |
| GET | `/api/v1/lots/search` | Text search, with similar fish |
| GET | `/api/v1/lots/{id}` | One lot |
| POST | `/api/v1/lots/{id}/bids` | Place a bid (buyer session) |
| GET | `/api/v1/lots/{id}/bids` | Bid history for a lot |
| POST | `/api/v1/lots/{id}/close` | Listing operator closes the auction |
| POST | `/api/v1/lots/{id}/allocate` | Listing operator allocates to the winning bid |
| POST, GET | `/api/v1/lots/{id}/review`, `/api/v1/lots/{id}/reviews` | The winning buyer reviews; anyone reads |
| GET | `/api/v1/landing-points`, `/api/v1/species` | Reference lists |
| GET, PUT | `/api/v1/buyers/{id}/preferences` | Buyer preference profile |
| GET | `/api/v1/buyers/{id}/recommendations` | Explainable matches for a buyer |
| GET | `/api/v1/discover/{public_slug}` | Public consumer profile from the publish-time snapshot |
| POST | `/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/auth/logout` | Accounts and the session cookie |
| GET | `/api/v1/auth/me` | The signed-in user |

Buyer agent (buyer session, except `agent/settings`):

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/mandates/draft` | Fields proposed from one sentence. Stores nothing |
| POST, GET | `/api/v1/mandates` | Save a draft mandate; list the buyer's mandates |
| GET | `/api/v1/mandates/{id}`, `/api/v1/mandates/{id}/runs` | One mandate with progress; its agent trace |
| POST | `/api/v1/mandates/{id}/approve`, `/pause`, `/resume`, `/cancel` | Mandate state changes |
| GET | `/api/v1/bid-proposals` | Proposals, filtered by `status` and `mandate_id` |
| POST | `/api/v1/bid-proposals/{id}/approve`, `/reject` | Approve (recheck, then bid) or skip |
| POST | `/api/v1/bid-proposals/approve-batch` | Approve several, each rechecked on its own |
| GET | `/api/v1/agent/settings` | Which demo controls are on |
| POST, DELETE | `/api/v1/push-subscriptions` | Web push for this browser |
| POST | `/api/v1/demo/outbid/{lot_id}`, `/api/v1/demo/reset` | Demo deployments only |

Interactive docs: `http://localhost:8000/docs`.

`GET /health` returns `{"status": "ok", "taxonomy_seeded": bool}`. `taxonomy_seeded` is false when the
species table is empty, which is a distinct failure mode from the API being down: the API answers 200,
but every identification and manual declaration fails on species resolution.

`POST /api/v1/fish/manual` takes multipart `file` plus a `species_id` form field and creates a
verified prediction directly, so a CV outage cannot strand a catch. It records
`model_version="manual-entry"` and `confidence=0.0` so the audit trail never implies the model agreed.

A knowledge card is only issued for a verified prediction. Requesting one for a pending prediction
returns `409` by design: an AI guess must not become a public commercial record.

`POST /api/v1/lots` splits one catch into `lot_count` lots (1 to `MAX_LOT_COUNT`, 50) of
`quantity_kg` each; every lot is its own auction with its own winner, and the response is the list.
`auction_minutes` is optional and must be one of `AUCTION_MINUTE_OPTIONS` (30, 60, 120, 180) in
`apps/main_api/services/lots.py`. Omitting it keeps the 60-minute default.

## Other ways to run

### `scripts/run_local.sh`

Starts PostgreSQL, applies migrations, seeds the taxonomy, then runs the CV service, the API and the
frontend together. It needs an NVIDIA GPU with CUDA-enabled PyTorch, and stops early without one. For a
machine without a GPU, use [Getting started](#getting-started).

```bash
"$PY" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
"$PY" -m pip install -e '.[cv,dev]'
(cd apps/frontend && pnpm install)
"$PY" -m scripts.make_synthetic_taxonomy     # once, unless you have the real dataset
bash scripts/run_local.sh
```

It also needs the model export and gate weights from
[AI species identification](#ai-species-identification). It does not add demo lots; with
`PELAGIS_DEMO_DATA=1`, run `"$PY" -m scripts.demo_data init` once it is up. `Ctrl+C` stops the three
processes; the database stays up until `docker compose down`.

To skip the frontend, set `PELAGIS_SKIP_FRONTEND=1`. To change ports, edit the port variables,
`NEXT_PUBLIC_API_BASE_URL` and `PELAGIS_CORS_ALLOW_ORIGINS` together in `.env`.

### Docker services

| Service | What it does |
|---|---|
| `db` | PostgreSQL + pgvector on port 55432 |
| `init` | Migrations, taxonomy (the synthetic fixture if `artifacts/` has none) and, with `PELAGIS_DEMO_DATA=1`, the demo logins, and the demo lots if none is open, then exits |
| `api` | Main API on `PELAGIS_MAIN_API_PORT`, with the E5 weights in the image; `data/` and `reports/` are mounted |
| `frontend` | `next build` and `next start` on `PELAGIS_FRONTEND_PORT`. `NEXT_PUBLIC_API_BASE_URL` is a build argument, so rebuild after changing it |
| `cv` | Off unless `COMPOSE_PROFILES=cv` is in `.env`. Needs the export under `ai/` and an NVIDIA GPU visible to Docker |

Stop with `docker compose down`; add `-v` to also delete the database.

### Seed scripts

| Script | What it writes |
| --- | --- |
| `scripts.make_synthetic_taxonomy` | The 11 species, marked synthetic. Refuses to overwrite a real dataset |
| `scripts.seed_taxonomy` | Loads that file into the database |
| `scripts.demo_data init` | Demo logins, plus the demo lots if none of them is open. Needs `PELAGIS_DEMO_DATA=1` |
| `scripts.demo_data reset` | Puts the whole demo back to its starting state. Deletes every other account, mandate and bid |
| `scripts.seed_demo_lots --reset` | The marketplace lots only. Clears every lot first |
| `scripts.seed_agent_demo --reset` | The agent's lots, price history and reviews. Clears Dewi's mandates |

The lot scripts need the landing points, so start the API once before running them on a new database.

### Testing on a phone

The phone must reach both servers, so use your machine's address for each. Start the API with
`--host 0.0.0.0`:

```bash
PELAGIS_CORS_ALLOW_ORIGINS=http://192.168.1.20:3000 \
  "$PY" -m uvicorn apps.main_api.main:app --host 0.0.0.0 --port 8000
cd apps/frontend
NEXT_PUBLIC_API_BASE_URL=http://192.168.1.20:8000 pnpm dev --port 3000 --hostname 0.0.0.0
```

## Verify the services

```bash
curl -fsS http://localhost:8000/health                       # API: status and taxonomy_seeded
curl -fsS http://localhost:8001/health                       # CV service, if it is running
curl -fsS http://localhost:8000/openapi.json | head -c 200   # API is serving
```

`{"status":"ok","taxonomy_seeded":false}` means the API is healthy but unseeded. Fix the taxonomy
file before debugging anything downstream of species resolution.

Confirm the browser is actually allowed to call the API. An empty `access-control-allow-origin` here
is the cause of nearly every "the frontend cannot reach the backend" report:

```bash
curl -si -X OPTIONS http://localhost:8000/api/v1/fish/identify \
  -H 'Origin: http://localhost:3000' \
  -H 'Access-Control-Request-Method: POST' | grep -i access-control-allow-origin
```

The default allow-list (`DEFAULT_CORS_ALLOW_ORIGINS` in `apps/main_api/config.py`) covers
`localhost` and `127.0.0.1` on both 3000 and 3111, with `allow_credentials=True` so the session
cookie survives the round trip.

## Run tests

Install the test tools first: `"$PY" -m pip install -e '.[dev]'`.

### Backend

The Python tests live in `evals/tests`, split by marker (`pyproject.toml` lists them).

```bash
"$PY" -m pytest evals/tests/unit -q          # no model, network or database
PELAGIS_DATABASE_URL=... "$PY" -m pytest evals/tests/integration -q   # needs a migrated, throwaway database
```

Database tests skip unless `PELAGIS_DATABASE_URL` is set. **Use a throwaway database:** the demo reset test
clears every lot, mandate and extra account in it. The retrieval and generation layers need the E5
model and the corpus; see [Evaluate](#evaluate).

Tests that build `MainSettings` must pass `_env_file=None`. Otherwise a developer's real `.env` overrides
the values under test, and a failing assertion can print a live key.

### Frontend

```bash
cd apps/frontend
pnpm test     # Vitest
pnpm lint
pnpm build    # type check plus production build
```

Component tests (`components/**/*.test.tsx`) run in jsdom, which needs Node 22.22 or newer. On
Node 20 the `lib/` tests still pass and the component file fails to start.

### End to end

The tests in `e2e/` drive the installed Chrome at 390 px, with no model called.
`agent-queue.spec.ts` goes through the approval queue (five tests) and `qr-print.spec.ts` checks that
the QR card prints on one page, on A4 and Letter. `image-abort.spec.ts` checks that a visitor who
leaves early cannot block a photo for the next one; it empties `.next/cache/images` and must run on
the machine that serves the frontend. They need the whole stack running with the demo
accounts and lots (`PELAGIS_DEMO_DATA=1`), and fresh queue data before each run:

```bash
"$PY" -m scripts.seed_agent_demo --reset --with-queue   # three pending proposals
# API with PELAGIS_AGENT_DEMO_MODE=1, frontend built and started on port 3010
cd apps/frontend
pnpm e2e                                   # or E2E_BASE_URL=http://host:port pnpm e2e
```

## AI species identification

The classifier needs the model export, the gate's SigLIP weights and a few extra packages. It runs
on CPU.

First, download the model export. It is not tracked in git (see `ai/results/` in
`.gitignore`), so a fresh clone has no weights. Get `results.zip` from the shared Google Drive
folder and unpack it into `ai/`:

```bash
# 1. Download results.zip from the shared folder:
#    https://drive.google.com/drive/folders/1hR3S90zmTi2V4ljUOtS5t88JW6-WCCv9?usp=drive_link
# 2. From the repository root, extract it into ai/ so the export lands at the default path:
mkdir -p ai && unzip results.zip -d ai
```

The export must end up at `ai/results/pelagis_dinov3_large_frozen/export/` (the default
`PELAGIS_CV_EXPORT_DIR` in `.env.example`) with `model_state_dict.pt`, `inference_config.json` and
`inference.py`. It is a DINOv3 ViT-L/16 with a frozen backbone and a linear head over the 11 species
(temperature 0.077, no abstain threshold).

In front of it sits a zero-shot "fish / not a fish" gate (`apps/cv_service/fish_gate.py`): SigLIP
ViT-B/16 compares the photo with fixed text prompts, and below the locked threshold (0.4795) the photo is
`rejected_not_fish`. It needs no training data. Its weights (about 800 MB) come from Hugging Face once:

```bash
"$PY" -m pip install -e '.[cv]'      # torch, torchvision, timm, open_clip_torch
"$PY" -c "import open_clip; open_clip.create_model_and_transforms('ViT-B-16-SigLIP', pretrained='webli')"
HF_HUB_OFFLINE=1 PELAGIS_CV_DEVICE=cpu "$PY" -m uvicorn apps.cv_service.main:app --host 0.0.0.0 --port 8001
```

`HF_HUB_OFFLINE=1` keeps the service from reaching the network at start-up. Weights are cached under
`HF_HOME` (default `~/.cache/huggingface`). Point `HF_HOME` at another drive if that one is short of
space. If the gate weights are missing, the service fails at start-up rather than running without
the gate; set `PELAGIS_CV_FISH_GATE=0` to run without it on purpose.

On a 4-thread laptop CPU, one photo takes about 2.0 s end to end (p50; the gate alone takes 335 ms).

With it running, `/operator` identifies a photograph instead of asking for the species. A photo that
is not a fish returns `rejected_not_fish` and the operator sees "This photo does not look like a
fish", then retakes it or picks the species by hand. There is no unknown-species gate: a fish outside
the 11 species is still given its closest species, which the operator must correct. Every accepted
prediction is confirmed or corrected by the operator before a knowledge card is generated.

**Shrimp, squid and crab are rejected on purpose.** The gate puts them on the "not a fish" side,
because they are the non-fish catch most often photographed at a landing site. If the marketplace
ever lists non-fish seafood, move those prompts in `apps/cv_service/fish_gate.py` to the fish side
(and their test photos to `fish/`), then re-run the evaluation below.

## Knowledge cards

Generated cards need three things. Without a key, a published lot gets a reference-notes card labelled
as sample data.

1. `GEMINI_API_KEY` in `.env`: cards run on Gemini by default (`PELAGIS_CARD_PROVIDER=gemini`). Or
   `PELAGIS_CARD_PROVIDER=openai_compatible` with the gateway's three `PELAGIS_LLM_*` values, or
   `PELAGIS_CARD_PROVIDER=opencode_go` with `OPENCODE_GO_API_KEY`.
2. The E5 weights in the local Hugging Face cache. The embedder is constructed with
   `local_files_only=True` so a request never triggers a download, which means fetching it once, on
   purpose:

   ```bash
   "$PY" -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-base')"
   ```

3. An approved corpus in the database (below). The Docker image already includes the E5 weights.

Cards are written by the writer-critic workflow on the gateway model, `PELAGIS_LLM_MODEL` (on OpenCode Go:
`gpt-6-luna` at `PELAGIS_OPENCODE_GO_REASONING_EFFORT`, default `low`): one writer call drafts one claim
per fact, and a claim verifier keeps only claims its cited evidence supports. A call Gemini served
instead is listed in the job trace under `served_by`.

Miss any of those and the endpoint answers `502 knowledge retrieval is temporarily unavailable`.
Even with all three, cards come back empty with the limitation `Belum ada informasi` until an
approved corpus is ingested: generation is fail-closed and will not assert anything it cannot cite.
That approval requires a human attestation and is deliberately not automated.

**The corpus is not in git.** `artifacts/` is ignored, so the commands below work only where the team's
`artifacts/knowledge_sources/` folder is present.
It holds 116 candidate chunks. The record of their review on 26 September 2026 could not be confirmed, so do not
rely on it: the corpus needs a new review, written to `review/approval.json` in that folder, before it is loaded
again. The sourced parts of the demo cards do not use the corpus. They were reviewed separately:
Checked against the saved source pages with AI assistance, approved by Jefanniel Nathan Marasabessy, 2 January 2027.
[docs/card-review.md](docs/card-review.md) lists every approved row and how the eight without a saved page were checked.
To load a reviewed corpus:

```bash
export PELAGIS_CORPUS_APPROVAL_KEY=$("$PY" -c "import secrets; print(secrets.token_hex(32))")
"$PY" -m scripts.corpus_pipeline approve --candidate-dir artifacts/knowledge_sources/candidates \
  --review-file artifacts/knowledge_sources/review/approval.json \
  --approved-dir artifacts/knowledge_sources/approved \
  --approval-manifest artifacts/knowledge_sources/approval-manifest.json \
  --reviewer "<your name>" --confirmation APPROVE
"$PY" -m scripts.corpus_pipeline ingest --approved-dir artifacts/knowledge_sources/approved \
  --approval-manifest artifacts/knowledge_sources/approval-manifest.json
```

### Knowledge sources

Every claim in a generated card cites one of 56 sources behind the 116 candidate chunks. Every species has evidence
for all six card categories (identity, physical traits, taste and texture, processing, commercial
uses, substitutes). Most come from reference databases; the rest are peer-reviewed papers, each
linked by DOI, plus a few trade and government fact sheets. The main groups:

| Source | Used for | Where |
|---|---|---|
| **FishBase** (14 species pages) | Identity, physical traits, size, commercial status for every species | [fishbase.se](https://www.fishbase.se), one summary page per scientific name |
| **FAO** (4 documents) | Tuna and mackerel catalogue, Nile tilapia fact sheet, tilapia in Asia | [FAO Species Catalogue Vol. 2: Scombrids](https://www.fao.org/4/ac478e/ac478e00.htm), [Nile tilapia fact sheet](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_niletilapia.htm), [Tilapias in Asia and the Pacific](https://www.fao.org/4/y5728e/y5728e05.htm) |
| **NOAA Fisheries** | Yellowfin tuna taste, texture and marketing | [Pacific yellowfin tuna](https://www.fisheries.noaa.gov/species/pacific-yellowfin-tuna) |
| **Peer-reviewed papers** (9) | Processing, products and local market uses | Food Chemistry [10.1016/j.foodchem.2008.09.078](https://doi.org/10.1016/j.foodchem.2008.09.078); Food Research [10.26656/fr.2017.7(S3).12](https://doi.org/10.26656/fr.2017.7(S3).12); J. Bangladesh Agric. Univ. [10.5455/JBAU.86202](https://doi.org/10.5455/JBAU.86202); Coastal and Ocean Journal [10.29244/coj.5.1.1-8](https://doi.org/10.29244/coj.5.1.1-8); Jurnal Manajemen dan Agribisnis [10.17358/jma.22.2.210](https://doi.org/10.17358/jma.22.2.210); Jurnal IPTEKS PSP [10.20956/jipsp.v6i12.7801](https://doi.org/10.20956/jipsp.v6i12.7801); J. Pharmaceutical and Sciences [10.36490/journal-jps.com.v8i2.936](https://doi.org/10.36490/journal-jps.com.v8i2.936); Manfish Journal [10.31573/manfish.v2i3.489](https://doi.org/10.31573/manfish.v2i3.489); Marinade [10.31629/marinade.v5i02.4962](https://doi.org/10.31629/marinade.v5i02.4962) |

Protein per 100 g on the card comes from published food-composition tables, cited on the card
itself and listed in `apps/frontend/lib/nutrition.ts` (TKPI 2017 by Kemenkes RI, the Malaysian
Food Composition Database, the Thai FCD, and the ASEAN tables via FAO/INFOODS).

Added after the first 49 chunks: FAO species sheets and catalogues for croakers, goatfishes, threadfins
and scombrids; the Sydney Fish Market seafood guide and the FRDC Fish Files (taste, texture and
substitutes); a Western Australian government fact sheet; Indonesian, Minangkabau and English
Wikipedia (only for what the market name *gembolo* refers to and for local names); and further papers
in Scientific Reports, Scientific Data, Ecology and Evolution, Heliyon, the Italian Journal of Food
Safety and Asian Fisheries Science. Each source's title and URL are in its chunk files in
the corpus folder.

Weaker evidence is scoped in the claim itself (genus-level taste for *Johnius* and *Upeneus*; gembolo's
facts scoped to the *Rastrelliger* mackerels). The verifier still drops a claim its evidence does not
carry, so a card field can stay empty even though its cell has a chunk (for example gembolo's taste).
`python -m evals.corpus_gaps` lists any cell without evidence.

**Gelama bunga has an empty card on purpose.** The corpus passages describe *Nibea albiflora*, and no source
confirms that Indonesian markets sell that species under this name. Until someone does, the card shows
"Spesies ilmiah belum dipastikan" and none of those passages is used. The CV label is unchanged. The switch is
`apps/main_api/services/unresolved.py`.

## Evaluate

Two evaluation suites feed one dashboard. Neither needs a database. The `evals/` suite reads the knowledge
corpus in `artifacts/knowledge_sources/`, which is not in git, so it runs only where that folder is
present. The recorded results are in git. The buyer agent has its own evaluation,
`"$PY" -m evals.agent.run`. Its core checks need no corpus, database or key.

| Suite | Measures | Needs |
| --- | --- | --- |
| `evals/` | Knowledge-card RAG: retrieval, claim grounding, the card pipeline, real-LLM cost | The E5 weights in the local cache. `OPENCODE_GO_API_KEY` only for the cost runs |
| `evaluation/cv/` | Species identification: six backbones on clean, corrupted, background, field and out-of-distribution photos, plus CPU latency | Nothing to view the committed results. Test photos and model exports to regenerate them |

### RAG suite and dashboard

One command runs the test suite with coverage, the retrieval, grounding and pipeline evaluations,
the code probes, the CV import, the weakness registry and the dashboard:

```bash
HF_HUB_OFFLINE=1 "$PY" -m scripts.quality --label baseline
```

It writes `reports/<label>/` (JSON artifacts, JUnit XML, coverage) and `reports/dashboard.html`.
`reports/` is generated and gitignored; the recorded baseline, including a copy of the dashboard,
lives in `evals/results/baseline/`.

The baseline run gives **35 passed, 15 failed**. The failures were
deliberate: each one is a weakness a fix had to close, and the dashboard lists them with their
computed evidence. The recorded iteration-1 run passes **all 71**
(`evals/results/iteration-1/tests.json`), and the iteration-2 run **all 84**
(`evals/results/iteration-2/tests.json`). The test layers can also run alone:

```bash
HF_HUB_OFFLINE=1 "$PY" -m pytest evals/tests -m unit -q        # no model load
HF_HUB_OFFLINE=1 "$PY" -m pytest evals/tests -q                # all layers
```

`evals/README.md` describes each layer and what the measurements can and cannot show.

### Real-LLM cost and model comparison

These call OpenCode Go and spend from its per-model allowance ($3 per 5 hours for each Luna model).
A full cost run costs about $0.07; the comparison runs 11 cards on each of six models.

```bash
"$PY" -m evals.cost_eval --label baseline --repeat 2
"$PY" -m evals.model_compare --label baseline
"$PY" -m evals.dashboard
```

Both the application client and the cost run send the `x-opencode-session` header the gateway
requires. The cost run drives the application client itself, so a missing header shows up as failed
cards. Its paths are `agent` (the graded card the product publishes) and `one_call` (the ungraded
one-call generator, kept only as a reference for W26).

The claim verifier experiment re-reads the claims of three agent-only cost runs (labels
`iter2-diagnosis`, `iter2-claims-2`, `iter2-claims-3`, about $0.01 each; archived in
`evals/results/iteration-2/claim_runs/`, copy them to `reports/<label>/`) and needs no key itself:

```bash
"$PY" -m evals.cost_eval --label iter2-claims-2 --paths agent --repeat 1   # one of the three runs
HF_HUB_OFFLINE=1 "$PY" -m evals.experiment_verifier --label current
```

It also needs the two compact NLI models in the local cache
(`MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli` and `-L12-`); the product does not use them.

### Species identification

The results for six linear-probe backbones are committed in `evaluation/cv/results/`, so the
dashboard shows them without running anything. To regenerate them:

1. Install the suite's extra dependencies: `"$PY" -m pip install -e '.[cv,cv-eval]'`
   (`rembg` in that extra is only needed for step 4).
2. Fetch the external test photos: `"$PY" -m evaluation.cv.prep.fetch_external_data`. Every image
   is recorded in `evaluation/cv/data/attribution.csv`.
3. Screen them with `"$PY" -m evaluation.cv.prep.contact_sheet`. The screening is locked in
   `evaluation/cv/protocol/screening.lock`; do not edit it once results exist.
4. Generate fish masks for the background slices: `"$PY" -m evaluation.cv.prep.make_masks`.
5. Train or download the linear-probe exports with `evaluation/cv/kaggle/pelagis_linear_probe.ipynb`
   (`evaluation/cv/kaggle/pack_kit.py` builds the Kaggle upload), and unpack them under `LP_DIR`.
6. Run every model, the CPU latency bench and the comparison:

```bash
PY="$PY" bash evaluation/cv/run_all.sh                    # everything
SKIP_EXISTING=1 PY="$PY" bash evaluation/cv/run_all.sh    # keep runs that already have predictions.csv
```

The two CV iterations after the baseline are also committed:

| Runs | What changed | Notebook / script |
| --- | --- | --- |
| `xf_*` (+ `_A`, `_B` folds) | Field photos added to the linear head, scored with photographer-level cross-fitting (`evaluation/cv/protocol/field_folds.lock`); merged by `evaluation.cv.merge_xfit` | `kaggle/pelagis_field_probe.ipynb`, `kaggle/pelagis_final_vit_b.ipynb` |
| `gated_vit_b*` | Temperature scaling plus the not-fish and unknown-species gates on ViT-B; `gated_vit_b_final` is the shipped model | `kaggle/pelagis_gated_vit_b.ipynb`, `kaggle/build_gated_vit_b.py` |

`evaluation/cv/results/compare/12_runs.csv` compares every run, and the paper figures are generated by
`evaluation/cv/artifact/figures.py`, `architecture.py` and `system_diagram.py`.

`evaluation/cv/data/` and `evaluation/cv/kaggle_outputs/` (about 9 GB with weights) are gitignored.
One model can also be run on its own:

```bash
"$PY" -m evaluation.cv.cv_suite --run lp_vit_l --export <export_dir>
"$PY" -m evaluation.cv.report lp_vit_l
```

### Fish gate (zero-shot)

The "fish / not a fish" gate is measured without the old training dataset, on photos with a clear
license:

```bash
"$PY" -m evaluation.cv.prep.fetch_fish_gate_test     # downloads the test photos + attribution.csv
"$PY" -m evaluation.cv.fish_gate_eval --model ViT-B-16-SigLIP --pretrained webli \
    --export ai/results/pelagis_dinov3_large_frozen/export
```

**Photos (91 after screening).** Each photo's URL, license and author is in
`evaluation/cv/data/fish_gate_test/attribution.csv`.

| Class | Photos | Source |
| --- | --- | --- |
| Fish | 43: 38 of 9 of the 11 species (bandeng, gelama bunga, kembung, nila, senangin, tenggiri 5 each; kuniran, tuna 3 each; mujair 2) and 5 fish outside the 11 (kakap, bawal, cakalang, kerapu, gurame) | iNaturalist research grade, CC0 / CC-BY / CC-BY-NC / CC-BY-SA; dead (catch or market) photos first |
| Not a fish | 48: plastic bucket, woven basket, ice cubes, market floor, human hand, wooden table, tarpaulin, shrimp, squid, crab | Openverse, Creative Commons |

Gulamah and gembolo have no photos: gembolo has no single scientific name to search for, and the
field fetcher has no gulamah taxon. Sixteen photos were dropped before scoring because their label
was ambiguous or they were duplicates (a bird or frog eating a fish, a lure, a fish-shaped floor sign,
four of six near-identical photos of the rapper Ice Cube). The reasons are in `evaluation/cv/protocol/fish_gate_exclusions.csv`.

**Protocol.** The prompts in `apps/cv_service/fish_gate.py` were fixed before any photo was scored.
Each source × class × species/query stratum is split at random (seed 0) into a calibration half
(22 fish, 24 not-fish) and a test half (21 fish, 24 not-fish). The targets are: non-fish
accepted ≤ 10%, fish rejected ≤ 5%.

**Threshold rule.** The rule is locked in `evaluation/cv/protocol/fish_gate_threshold.lock`
(2026-12-19), before any team photo was added. The threshold is the midpoint between the highest
not-fish score (0.0206) and the lowest fish score (0.9383) in the calibration half: **0.4795**. The
first rule, "the highest threshold that rejects at most 5% of calibration fish", gave 0.9698, which
sits right at the edge of the fish scores. It was replaced after the test half had already been
scored, so the internet test-half numbers at 0.4795 are not a clean held-out result. The team
photos will be.

**Results on the internet test half** (95% Wilson intervals):

| Gate | Threshold (rule) | Non-fish accepted | Fish rejected | Gate latency p50 / p95 (4-thread CPU) | Meets targets |
| --- | --- | --- | --- | --- | --- |
| CLIP ViT-B/32 (openai) | 0.8465 (≤ 5% calibration fish) | 0/24 = 0% (0–13.8%) | 2/21 = 9.5% (2.7–28.9%) | 128 / 168 ms | no |
| SigLIP ViT-B/16 (webli) | 0.9698 (≤ 5% calibration fish) | 0/24 = 0% (0–13.8%) | 1/21 = 4.8% (0.8–22.7%) | 335 / 382 ms | yes |
| **SigLIP ViT-B/16 (webli), shipped** | **0.4795 (midpoint, locked)** | **0/24 = 0% (0–13.8%)** | **1/21 = 4.8% (0.8–22.7%)** | 355 / 496 ms | yes |

With the ViT-L species model and the shipped gate, a photo takes 2.05 s p50 and 2.09 s p95 end to end on the same laptop. Latency varies between runs on this laptop: the first SigLIP run measured 335 / 382 ms for the gate alone.

The two gates differ by one photo on the test half, so the intervals overlap. SigLIP was chosen
because its scores separate the classes more clearly. Its highest non-fish score is 0.24 (a
tarpaulin), and every fish but one scores above 0.93. The one exception is a fish photographed
inside a net in the water, at 0.07. CLIP's highest non-fish score (a squid, 0.79) is above its
lowest fish (0.65). With 21 and 24 test photos the intervals are wide: a true non-fish acceptance
rate of up to about 14% cannot be ruled out. Results and per-photo scores are in
`evaluation/cv/results/fish_gate/`.

**Team photos.** Put the team's own photos in `evaluation/cv/data/team_photos/fish/` and
`.../not_fish/`. That folder is tracked in git, so only add photos the team owns or may share. Team
photos are a new test set. They are never used for calibration, and the evaluation reports them
separately (`team_test`) at the locked threshold of 0.4795. While the folders are empty, it runs on
the internet photos alone. The script stops if the calibration half no longer reproduces the locked
threshold.

### Iteration 2: architecture x model experiment

```bash
HF_HUB_OFFLINE=1 "$PY" -m evals.iteration2_gold --label iteration-2
HF_HUB_OFFLINE=1 "$PY" -m evals.iteration2 --label iteration-2 --judge glm-5.3-flash --repeat 1 --critic-variants e5
```

The first grades the 221 locked gold claims (`evals/protocol/claims_gold.csv`, AI-assisted
annotation reviewed by the team) with every candidate critic and judge. The second generates cards
for {four-expert graph, writer-critic} x {gpt-5.6-luna, gpt-6-luna} and scores their claims with the
judge. Results are recorded in `evals/results/iteration-2/`.

### Iteration 3: fact coverage and reasoning effort

Supported claims per card can be inflated by splitting one sentence into several claims, so the
headline card metric is now **fact coverage**: the share of 243 locked atomic evidence facts
(`evals/protocol/facts_gold.csv`, AI-assisted annotation reviewed by the team) that a card states
with a supported claim.

```bash
HF_HUB_OFFLINE=1 "$PY" -m evals.iteration3 --label iteration-3 --judge glm-5.3-flash
HF_HUB_OFFLINE=1 "$PY" -m evals.coverage_rescore --report reports/iteration-2/matrix.json --judge glm-5.3-flash
```

The first generates cards on the current corpus and scores faithfulness and coverage; the second adds
coverage to cards generated earlier. The 11-species reasoning-effort sweep is recorded in
`evals/results/iteration-3/effort_sweep_11_coverage.json`: `low` covers 84.0% of facts at $0.70 per
1,000 cards, against 77.0% at $0.96 for the model default, so `low` is the shipped setting.

### Compare a change against the baseline

After changing the RAG pipeline or the classifier, run the same suite under a new label:

```bash
HF_HUB_OFFLINE=1 "$PY" -m scripts.quality --label current
```

The dashboard then shows each target metric as baseline, target and current, and
`reports/comparison.json` lists every test that was fixed or regressed.

### Iteration documentation

Each iteration is recorded as findings, then fixes, then a re-test, in `evals/results/<iteration>/`.
The documents are generated by `"$PY" -m evals.iteration --name <iteration> --baseline <run> --current <run>`
from the run artifacts, so their numbers are never typed by hand. Iteration 2 is measured against
iteration 1's archived artifacts (copy `evals/results/iteration-1/*.json` to `reports/iteration-1/`).

| Document | What it holds |
| --- | --- |
| [`evals/results/iteration-2/CYCLES.md`](evals/results/iteration-2/CYCLES.md) | **Latest.** Every card that reaches a buyer passes the claim critic (W19); card runs leave a stage trace (W12); the claim verifier re-tested on real expert claims (W26, W29, R2) |
| [`evals/results/iteration-2/REPORT.md`](evals/results/iteration-2/REPORT.md) | Every iteration-2 fix (F19, F20 product; E8 to E13 evaluation), the verifier experiment, what is still open |
| [`evals/datasets/grounding_real_claims.json`](evals/datasets/grounding_real_claims.json) | 345 labelled real claim atoms and 23 fresh traps; labels by an AI assistant, **pending human review** |
| [`evals/results/iteration-1/CYCLES.md`](evals/results/iteration-1/CYCLES.md) | The three main RAG cycles of iteration 1, each with the finding, the product and evaluation fixes, and the re-test |
| [`evals/results/iteration-1/REPORT.md`](evals/results/iteration-1/REPORT.md) | Every fix (F1 to F18 product, E1 to E7 evaluation) with its source finding, files, tests and metrics; the experiments; what is still open |
| `evals/results/iteration-1/dashboard.html` | The dashboard, baseline against iteration 1 |
| `evals/results/iteration-1/iteration.json` | The same record for tools |

Every fix names the finding it came from: W* from the baseline registry in `evals/findings.py`, R* from
the review critique. A change without a source finding does not go in.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| Browser console shows a CORS error | The frontend's origin is not in `PELAGIS_CORS_ALLOW_ORIGINS`. Run the OPTIONS check in [Verify the services](#verify-the-services). An API started directly with uvicorn does not read this setting from `.env`; export it |
| `pnpm not found`, backend starts anyway | Install pnpm, or keep going with `PELAGIS_SKIP_FRONTEND=1` |
| `Frontend dependencies missing` | `cd apps/frontend && pnpm install` |
| `PyTorch is not installed in .venv` | The `cv` extra was never installed. The script prints the exact two commands to run |
| `cannot see a CUDA device` | Torch is installed without CUDA support. Reinstall from the cu128 index |
| No demo logins, or sign-in fails with `invalid username or password` | `PELAGIS_DEMO_DATA` is not `1` in `.env`. Set it and restart the API |
| Seeding lots fails with a foreign key error | The landing points do not exist yet. Start the API once, then run the seed again |
| Agent makes no proposals | It needs `PELAGIS_AGENT_ENABLED=1`, `PELAGIS_AGENT_WORKER_ENABLED=1` and a model key, and then an API restart |
| `Missing .venv` | No virtualenv found at `.venv`. The script accepts both `bin/` (POSIX) and `Scripts/` (Windows) layouts |
| `/health` reports `taxonomy_seeded: false` | The species table is empty. Run `"$PY" -m scripts.make_synthetic_taxonomy`, then `"$PY" -m scripts.seed_taxonomy` |
| Identification returns 503 | The CV service is down or was never started (no torch). Use `POST /api/v1/fish/manual` to keep publishing |
| Knowledge card returns 502 | The card provider's key is blank, or the provider (and the Gemini fallback, if set) is unreachable. Identification and verification are unaffected |
| Knowledge card returns 409 | The prediction is still `pending`. Verify the species first |
| `EADDRINUSE` on startup | A previous run is still bound. Override the port, or stop the old process |
| Frontend loads but every request fails | Check the `API base` line the run script prints. It is compiled into the browser bundle, so it must be reachable *from the browser*, never an internal hostname |

## Repository layout

```text
apps/
  frontend/       Next.js 16 app: App Router, Tailwind 4, design tokens
  main_api/       FastAPI: identification, knowledge cards, auctions, the buyer agent (agent/)
  cv_service/     FastAPI: fish gate and DINOv3 inference
  common/         Shared image validation
alembic/          Schema migrations
docker/           Caddyfile and the init script
docs/             Architecture, agent spec and plan, deployment, demo runbook
scripts/          run_local.sh, seeding, demo reset, backup, corpus pipeline, quality.py
evals/            Python tests (evals/tests), knowledge-card and agent evaluations, results
evaluation/cv/    Species-identification evaluation suite and committed results
```

Not in git: `ai/results/` (model weights), `artifacts/` (taxonomy and knowledge corpus), `data/`
(uploaded photos) and `reports/` (generated evaluation output).
