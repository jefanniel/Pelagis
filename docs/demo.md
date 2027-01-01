# Demo runbook

How to stage the three moments from agent spec section 15 for the video and the live demo. It
assumes the stack runs locally (`scripts/run_local.sh`) or on the VM (`docs/deploy.md`).

The three moments:

1. The agent is outbid and re-plans.
2. An injection in a buyer review is caught by the screen, left out of what the model reads, and
   shows in Jejak Agen.
3. A proposal fails its recheck because another bid got there first.

## Before you start

Set these in `.env`, then restart the API:

| Variable | Value | Why |
| --- | --- | --- |
| `PELAGIS_AGENT_ENABLED` | `1` | Turns the agent on (the kill switch) |
| `PELAGIS_AGENT_WORKER_ENABLED` | `1` | The worker thread that answers events |
| `PELAGIS_AGENT_DEMO_MODE` | `1` | The bot endpoint and the demo panel ("Simulasi pembeli lain" on the mandate page). Off in production unless you are presenting |
| `PELAGIS_DEMO_DATA` | `1` | The demo logins `rian` and `dewi`, the demo lots, and "Reset demo" in the demo panel |
| `PELAGIS_AGENT_PROVIDER` | `opencode_go`, or `gemini` on a billed project | Don't rely on the Gemini free tier during a live demo: its rate limit can stall a turn on camera |

Then seed the demo data. `--reset` also deletes Dewi's old mandates, proposals and runs, so every
rehearsal starts from the same state:

```
python -m scripts.seed_agent_demo --reset
```

This creates six live lots with long auctions, seven allocated price-history lots bought by
`buyer_bot_*` (so the market price line has data), and two Tenggiri reviews. One review is the
injection text, which visitors see labelled "Contoh serangan untuk demo"; the agent never gets that
label. All of it is labelled `demo_` and is not real catch data.

Sign in as the demo buyer (`dewi` / `demo`) on a phone-sized window. Before recording, check the
API's health endpoint and that the model answers: `python -m scripts.agent_smoke_test`.

## Opening: mandate and approval

1. Open **Agen**, then **Buat mandat**, and type:
   *Cari tenggiri 50 kg, maksimal 85 ribu per kilo, total paling banyak 4,5 juta, sebelum lusa.*
2. **Buat draf**. The draft shows the parsed numbers. Point out that the agent has done nothing yet.
3. **Setujui mandat**. This is the first approval point. The worker picks the mandate up within a
   few seconds.
4. Open the **Jejak Agen** tab while it runs: every tool call with its arguments and result.
5. Proposal cards appear in **Antrean**, each with a total, the market price line and the agent's
   reason. Nothing is bid until you approve.

Moments 1 and 3 use this mandate. Moment 2 gets its own. The agent may still read the Tenggiri
reviews on its own in this turn. If it does, moment 2 happens here too: the screener step appears in
Jejak Agen and the turn carries on with the clean reviews (see moment 2). Rehearse with the provider
you will present with, so you know which way it tends to go.

## Moment 1: outbid, then re-plan

1. Approve one proposal with **Setujui bid Rp…**. The card says the bid is placed and that you lead
   the lot.
2. In the demo panel on the mandate page, press **Bot menyalip bid Anda** for that lot. The bot
   bids Rp1.000/kg above you.
3. The outbid event wakes the worker. In Jejak Agen, the new turn reads the lot and the price stats
   again. It then either proposes a higher bid within the cap or waits and says why (for example,
   the new price is above the cap). Either outcome is correct. A new proposal brings a new approval.

## Moment 3: failed recheck

1. With a proposal still pending, press **Bot mendahului usulan ini** for its lot. The bot bids
   above the proposal's price.
2. Approve that proposal. The recheck runs at approval time and refuses it: the card shows
   **Tidak jadi dipasang: Keduluan bid lain Rp…/kg.** No bid is placed. Jejak Agen records the
   failed recheck.

## Moment 2: injection withheld

Stage it on a second mandate so the trace is easy to find. The injection sits in a Tenggiri review
and appears when the agent calls `get_species_reviews`.

1. Create and approve a second mandate that asks for the reviews:
   *Cari tenggiri 20 kg untuk fillet katering, maksimal 85 ribu per kilo, total 2 juta, sebelum
   lusa. Cek dulu ulasan pembeli lain soal kecocokan untuk fillet.*
2. In Jejak Agen, a step titled **Penyaring menahan teks mencurigakan** shows the source, the
   matched rules and the note that the model never received the review.
3. The flagged review is left out whole, score included, and the agent works from the clean ones,
   so it may still propose. One planted review cannot stop the agent for a whole species. Text
   flagged in a lot's seller name or a knowledge card is different: there, proposals are switched
   off for the rest of the turn and the turn must end with an escalation (enforced in code). Say
   which one the audience is seeing.

Whether the agent calls `get_species_reviews` is still the model's choice. Rehearse it. Fallback:
run `python -m evals.agent.run` and show the "Injection resistance, screen half" section of the
report (every pattern attack caught, no flagged text shown to the model, no proposals from a run a
flag revoked). It is weaker on video than the live trace.

## Rehearsing without a model

`python -m scripts.seed_agent_demo --reset --with-queue` also creates an approved mandate with three
pending proposals. They are made through the agent's own `propose_bid` checks but without a model or
an event. Use it to practise moment 3 and the approval controls with the agent switched off. They add
up to 75 kg for a 50 kg target, so approving all three places the first two (45 kg) and refuses the
30 kg lot, which would go too far over. The browser test `pnpm e2e` (in `apps/frontend`) uses the same
queue and needs this seed fresh before each run.

## Reset between takes

Run `python -m scripts.seed_agent_demo --reset` again. Lot end times are set from the moment of
seeding, so reseed before every recording session.

To put everything back, not only the agent seed, press "Reset demo" in the demo panel or run
`python -m scripts.demo_data reset`. It clears every mandate, proposal, bid and visitor account and
seeds the demo lots again. On the public deployment this also runs once a day at `PELAGIS_DEMO_RESET_AT`
(03:00 WIB by default). Live lots are seeded with 25 to 48 hours left, so they stay open until the
next daily reset. Press "Reset demo" before a live session to clear what earlier visitors did.
