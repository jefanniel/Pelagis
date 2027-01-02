# Deploying Pelagis on one VM

The whole stack runs on a single Linux VM with Docker: Postgres (pgvector), the
FastAPI API with the agent worker and the E5 embedder, the CV service (DINOv3
ViT-L classifier and SigLIP fish gate, on CPU), the Next.js frontend, and Caddy
in front with automatic HTTPS.

`docker-compose.prod.yml` is an override on `docker-compose.yml`. Not yet run
end to end: Docker was not available where it was written. The YAML parses and
the merge was checked by hand; do the first start below on a throwaway VM or
watch it closely.

## Size

### Memory

Measured on 2026-12-19 by loading each service as it runs and exercising it
(Windows working set, CPU only; Linux RSS is about the same or a little lower):

| Process | Measured peak | Limit in prod compose |
|---|---|---|
| CV service: DINOv3 ViT-L + SigLIP ViT-B/16, three photos classified | 2.5 GB | 3 GB |
| API: FastAPI, SQLAlchemy, LangChain, agent, E5-base loaded, 32-passage batch | 2.2 GB (0.2 GB before E5) | 3 GB |
| Next.js server (`next start`) | 0.1 GB | 768 MB |
| Postgres 16, default `shared_buffers` (estimate, not measured) | about 0.3 GB | 1 GB |
| Caddy (estimate) | under 0.05 GB | 256 MB |
| Demo reset service, one reset | 0.08 GB | 256 MB |
| OS, Docker daemon, page cache headroom (estimate) | about 0.8 GB | |
| **Total** | **about 6 GB** | |

LLM calls (agent, cards, mandate drafts) go to the provider's API and use no
local memory beyond the API process above.

### Recommendation

- **Minimum: 4 vCPU, 8 GB RAM, 4 GB swap, 40 GB SSD.** About 2 GB to spare at peak.
  Build the images one at a time on an 8 GB VM (`COMPOSE_PARALLEL_LIMIT=1`),
  or build elsewhere and push.
- **Comfortable: 4 vCPU, 16 GB RAM.** Builds in parallel and leaves room for a
  second API worker or a larger Postgres cache later.
- A GPU is not needed. On a 2-core laptop CPU (i3-1115G4) one identification
  took about 3.6 s; a 4-vCPU server should be similar or faster. E5 query
  embedding took about 80 ms.
- Disk (estimates): API image about 3 GB (CPU torch plus E5), CV image about
  3 GB, frontend image about 1 GB, model export 1.2 GB, SigLIP weights 0.8 GB,
  plus Postgres and uploaded photos.

## Before the first start

1. **DNS:** an A record for the domain pointing at the VM. Caddy cannot get a
   certificate until it resolves.
2. **Firewall:** open 22, 80 and 443 (TCP) and 443/UDP. Nothing else: Postgres,
   the API, CV and Next are not published in production.
3. **Docker:** Docker Engine with Compose 2.24 or newer (the override uses `!reset`).
4. **Swap:** on an 8 GB VM, add a 4 GB swap file.
5. **Code and model:** copy the repository, and `ai/results/pelagis_dinov3_large_frozen/export`
   (1.2 GB, not in git) to the same path on the VM.
6. **`.env`:** start from `.env.example` and set at least:

   | Key | Value |
   |---|---|
   | `PELAGIS_DOMAIN` | the public hostname, for example `pelagis.example.id` |
   | `PELAGIS_ACME_EMAIL` | a team address for certificate notices |
   | `PELAGIS_DB_PASSWORD` | `openssl rand -hex 24` (letters and digits only) |
   | `PELAGIS_SESSION_SECRET` | `openssl rand -hex 32` |
   | `PELAGIS_CV_EXPORT_DIR`, `PELAGIS_CV_MODEL_VERSION` | as in `.env.example` |
   | `PELAGIS_LLM_BASE_URL`, `PELAGIS_LLM_API_KEY`, `PELAGIS_LLM_MODEL` | your OpenAI-compatible gateway's endpoint, key and pinned model id: DeepSeek runs the agent, mandate drafts and cards. No defaults. Check with `docker compose exec main_api python -m scripts.llm_smoke` |
   | `PELAGIS_AGENT_REASONING_EFFORT` | `low` (as in `.env.example`): sent as `reasoning_effort` for agent turns and mandate drafts. Blank sends none |
   | `PELAGIS_LLM_MAX_COMPLETION_TOKENS` | `8192` (as in `.env.example`); output cap for reasoning + answer tokens so gateways defaulting to 1024 do not truncate card JSON. Blank leaves it unset |
   | `GEMINI_API_KEY` | **recommended.** Writes and checks the knowledge cards, and takes a gateway call once when the gateway times out, returns a 5xx or a 429, is busy with another call, or sends an empty or cut-off reply. Without it lots get the reference-notes card and such a gateway call fails as before |
   | `PELAGIS_CARD_PROVIDER` | `gemini` (the default): cards on `PELAGIS_CARD_GEMINI_MODEL` (`gemini-3.5-flash-lite`) while the agent and mandate drafts stay on the gateway. `openai_compatible` puts cards on the gateway, whose 4,096-token output cap cuts most cards off |
   | `PELAGIS_CARD_PUBLISH_TIMEOUT_SECONDS` | `20` (the default): per card call, with no retries, when a lot is published before its card job finished. Past it the lot publishes with the reference-notes card, which it keeps |
   | `PELAGIS_LLM_MAX_CONCURRENCY` | `4` (the default): gateway calls in flight at once from the API process, one under the gateway's 5 per workspace. `0`: no limit |
   | `PELAGIS_LLM_TIMEOUT_SECONDS` | `25` (the default): per gateway call. A call still in the gateway's queue after this goes to Gemini (`queue_timeout`) instead of waiting up to 60 s |
   | `OPENCODE_GO_API_KEY` | only with `PELAGIS_AGENT_PROVIDER=opencode_go` or `PELAGIS_CARD_PROVIDER=opencode_go` |
   | `PELAGIS_AGENT_ENABLED` | **`1`, required for the demo.** Off (the default), no agent run ever calls the model |
   | `PELAGIS_AGENT_WORKER_ENABLED` | **`1`, required for the demo.** Off (the default), nothing picks up a mandate's events, so no proposal is ever made |
   | `PELAGIS_VAPID_PUBLIC_KEY`, `PELAGIS_VAPID_PRIVATE_KEY`, `PELAGIS_VAPID_SUBJECT` | from `scripts/generate_vapid_keys.py`, for push |
   | `PELAGIS_AGENT_DEMO_MODE` | `1` only for a demo deployment |
   | `PELAGIS_DEMO_DATA` | `1` only for a demo deployment: the public demo logins and lots, reset once a day (see "Demo deployment") |
   | `PELAGIS_DEMO_RESET_AT` | time of the daily demo reset, 24-hour `HH:MM`, `03:00` if unset |
   | `PELAGIS_DEMO_RESET_TIMEZONE` | the zone that time is in, `Asia/Jakarta` if unset |

   The compose file sets the database URL, CORS origin, secure cookies, the CV
   device and the image directory itself; values for those in `.env` are overridden.
7. **Check it:** `sh scripts/deploy_check.sh`. With `PELAGIS_DEMO_DATA=1` it stops with
   `DEPLOY CHECK FAILED` and a non-zero exit unless both agent settings above are on.
   Without them the site starts normally and the agent silently does nothing. It also
   stops when a model name is longer than the database column it is saved in. The
   start and update commands below run it first and stop if it fails.

## Start

```sh
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
sh scripts/deploy_check.sh && COMPOSE_PARALLEL_LIMIT=1 $COMPOSE build && $COMPOSE up -d
$COMPOSE logs -f caddy api cv
```

`init` runs migrations and seeds the taxonomy and landing points, then exits;
the API waits for it. The CV service downloads the SigLIP weights (about
0.8 GB) on its first start, so identification answers 503 for a few minutes.

Check:

```sh
curl -fsS https://$PELAGIS_DOMAIN/health
$COMPOSE ps          # every service "running" or "healthy", init "exited (0)"
docker stats --no-stream
```

## Update

```sh
git pull   # or copy the new code
# init runs the new migrations before the API restarts
sh scripts/deploy_check.sh && COMPOSE_PARALLEL_LIMIT=1 $COMPOSE build && $COMPOSE up -d
```

The Python images install exact versions with hashes from `requirements/api.txt` and
`requirements/cv.txt` (`cv-gpu.txt` for the local GPU build), so a rebuild gets the
same packages. After changing dependencies in `pyproject.toml`, run
`sh scripts/lock_requirements.sh` (needs [uv](https://docs.astral.sh/uv/)) and commit
the result. The locks are for x86-64 Linux; an ARM VM needs its own.

## Data

| Volume | Holds | Lost means |
|---|---|---|
| `pelagis_pgdata` | the database | everything |
| `pelagis_data` | uploaded catch photos | lot photos |
| `caddy_data` | certificates and ACME account | re-issue (rate-limited) |
| `pelagis_cv_hf` | SigLIP weights | a re-download |

Nightly backup with `scripts/backup.sh`, kept 14 days. It creates `backups/`
(gitignored) itself, writes `backups/pelagis-YYYY-MM-DD.dump`, and exits
non-zero, keeping nothing, if `pg_dump` did not produce an archive. Run it once
by hand after the first start and check that a dump appeared:

```sh
scripts/backup.sh && ls -l backups/
```

Then add it to the crontab of a user in the `docker` group:

```sh
0 2 * * * /srv/pelagis/scripts/backup.sh >> /srv/pelagis/backups/backup.log 2>&1
```

A failed night shows as `backup: pg_dump failed` or `backup: pg_dump wrote no
archive` in `backups/backup.log`. Check the log and the newest dump's date now
and then (`ls -lt backups | head -3`); cron does not tell anyone on its own
unless `MAILTO` is set.

Copy `backups/` off the VM as well. Photos: `mkdir -p backups && docker run --rm -v pelagis_pelagis_data:/d -v $PWD/backups:/b alpine tar czf /b/photos-$(date +%F).tgz -C /d .`
(the volume name carries the compose project prefix; `docker volume ls` shows it).

Restore: `pg_restore -U pelagis -d pelagis --clean` inside the `db` container.

## Demo deployment

The competition deployment is a public demo: the README lists the logins
`rian` / `demo` and `dewi` / `demo`, and every lot is synthetic. It runs with
`PELAGIS_DEMO_DATA=1`. Without that setting none of this exists: no demo
logins, no demo lots, no reset. It also needs `PELAGIS_AGENT_ENABLED=1` and
`PELAGIS_AGENT_WORKER_ENABLED=1`; `scripts/deploy_check.sh` fails without them.

- **Seeding.** `init` creates the two demo accounts, and the demo lots if none of
  them is open (`python -m scripts.demo_data init`). The `demo-reset` service makes
  the same check when it starts, so a redeploy or a reboot never leaves the
  marketplace without lots. Seeding replaces the old demo lots and the bids,
  proposals and reviews on them. Accounts, mandates and lots published by hand
  stay. While any demo lot is open, nothing changes.
- **Daily reset.** The `demo-reset` service puts the deployment back to its
  seed state once a day at `PELAGIS_DEMO_RESET_AT` in
  `PELAGIS_DEMO_RESET_TIMEZONE` (03:00 Asia/Jakarta by default). Starting or
  redeploying the stack does not reset it. A reset is one transaction, so a failed
  one leaves the old data as it was. It logs `demo reset FAILED` and is tried
  again every ten minutes until it works; `$COMPOSE logs demo-reset` shows the
  result and the next reset time. A reset deletes every mandate, proposal, bid, review, buyer profile
  and account that visitors made, then seeds the demo accounts and lots again.
  The taxonomy, knowledge cards, uploaded photos and the demo accounts' own push
  subscriptions stay. With demo data off the service idles. The sign-in page tells
  visitors about the reset and names 03.00 WIB, so change `T.demo.resetNotice` in
  `apps/frontend/lib/account/strings.ts` if you change the time.
- **Lots stay open all day.** A reset seeds the live lots with 25 to 48 hours
  left, so each one is still open at the next daily reset unless an operator
  closes it. To show a lot being won, sign in as `rian`, then close and allocate it.
- **On demand.** "Reset demo" in the demo panel (on a mandate's page) does the
  same through `POST /api/v1/demo/reset`. Any signed-in user can press it,
  at most once a minute.
- **By hand.** `$COMPOSE exec api python -m scripts.demo_data reset`.

**When an agent run fails.** Jejak Agen shows a plain reason and a "Kode giliran", and the API never
returns the error itself. Find it with `$COMPOSE logs api | grep -A 40 <kode giliran>`. Logs start again
when the container is recreated; the error also stays in `agent_runs.error`.

**When a fish card fails.** The API answers with a plain reason and a `job_id`, never the error itself.
Find it with `$COMPOSE logs api | grep -A 40 <job_id>`.

A reset during an agent run can make that run fail when it writes to a mandate
that no longer exists. The worker marks it failed; nothing else is affected.

## Notes

- One origin: the browser reaches the API at `https://$PELAGIS_DOMAIN/api/v1/...`,
  so no CORS preflight in practice and the session cookie is first-party.
  `/api/qr/*` is a Next.js route and stays with the frontend.
- Web push needs HTTPS, which Caddy provides; the VAPID keys must not change
  after buyers subscribe, or every subscription stops working. The API sends
  pushes out to `fcm.googleapis.com`, `*.push.apple.com`,
  `*.push.services.mozilla.com` and `*.notify.windows.com` only, so allow
  outbound HTTPS to those if the VM's egress is filtered.
- The API runs one process. The agent worker is a thread in it; do not add
  uvicorn workers without moving the worker out first.
- Photos sent at the same time are recognised one by one. Time limits, from the
  inside out: 30 s per photo (`PELAGIS_CV_TIMEOUT_SECONDS`), 30 s waiting for a
  turn (`PELAGIS_CV_MAX_WAIT_SECONDS`), 70 s in the page (`lib/api/fish.ts`).
  Caddy and the CV service set none. So three photos in a row fit while one
  takes up to 15 s. With `PELAGIS_CV_MAX_WAITING=2`, a fourth is told to try again.
- Model calls at the same time. The gateway serves 5 calls per workspace and
  queues 10 more for up to 60 s; past that it answers 429 "concurrency limit".
  In the API process:
  - the worker runs one turn at a time, so two buyers' turns in the same tick
    run one after the other, never together;
  - a mandate draft (a buyer's request) can overlap a turn;
  - the demo bot only places a bid; the turn that bid triggers is the worker's
    next one. It never calls the model itself;
  - cards run on Gemini (`PELAGIS_CARD_PROVIDER=gemini`), not on the gateway.

  One gate per process (`PELAGIS_LLM_MAX_CONCURRENCY=4`) keeps this process to
  four gateway calls, leaving a slot for anything else on the workspace. With
  `GEMINI_API_KEY`, a call that finds the gate full, gets the 429, cannot reach
  the gateway, or is still
  in the gateway's queue after `PELAGIS_LLM_TIMEOUT_SECONDS` (25 s) goes to
  Gemini at once, and the step in Jejak Agen says why. Without it, the call
  waits for the gate, and a timeout or 429 is retried twice.
- Known limit: some model calls hold an API worker thread, and nothing caps how
  many run at once. They are the card made while a lot is published, the card of
  a catch named by hand, and the card job after a species is confirmed. All
  routes share one pool (40 threads by default), so many of these together
  would slow the whole site. Accepted for now: few operators publish at the
  same moment. Mandate drafts are capped (`PELAGIS_AGENT_DRAFT_CONCURRENCY`).
- A turn whose model calls fail (the gateway and Gemini both) uses no turn of the
  mandate. The worker tries the same events again after 1 and then 3 minutes;
  the mandate page says when each time. After the third failure the events wait
  15 minutes and start over, up to 3 times and never past the deadline (about
  an hour in all). The buyer gets one push when the first wait starts, and one
  when the agent stops trying and asks them to pause and resume the mandate.
- A GPU VM: drop the `cv` block from the override and keep the base GPU build.
