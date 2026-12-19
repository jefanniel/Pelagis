'use client'

import { useCallback, useState } from 'react'
import { Button } from '@/components/common/button'
import { rp } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { failureText, usePoll } from '@/lib/agent/use-poll'
import { demoOutbid, listProposals, type Proposal } from '@/lib/api/agent'

const T = ID.demo

/**
 * Demo mode only (spec section 15): a bot buyer bids on a lot of this mandate,
 * to stage "outbid, the agent re-plans" on a placed bid and "beaten to it, the
 * recheck fails" on a pending one. The page renders this only when the API
 * says demo mode is on, and the endpoint itself 404s otherwise.
 */
export function DemoPanel({ mandateId, onChange }: { mandateId: string; onChange: () => void }) {
  const fetcher = useCallback(() => listProposals({ mandateId }), [mandateId])
  const { data, reload } = usePoll<Proposal[]>(fetcher, 10_000)
  const [busyLot, setBusyLot] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)

  // One button per lot. A pending proposal wins over a placed one: after the
  // agent re-bids an outbid lot, the new pending usulan is the one to beat.
  const byLot = new Map<string, Proposal>()
  for (const p of data ?? []) {
    if (p.kind !== 'bid' || !p.lot || (p.status !== 'pending' && p.status !== 'placed')) continue
    const seen = byLot.get(p.lot.id)
    if (!seen || (seen.status === 'placed' && p.status === 'pending')) byLot.set(p.lot.id, p)
  }

  async function bot(lotId: string) {
    setBusyLot(lotId)
    setNote(null)
    try {
      const result = await demoOutbid(lotId)
      setNote(T.done(lotId, rp(result.amount_per_kg)))
      void reload()
      onChange()
    } catch (cause) {
      setNote(`${T.failed} ${failureText(cause)}`)
    } finally {
      setBusyLot(null)
    }
  }

  return (
    <section
      aria-labelledby="demo-heading"
      className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-dashed border-line-strong p-4"
    >
      <h2 id="demo-heading" className="text-h3 text-ink">
        {T.title}
      </h2>
      <p className="text-body-sm text-ink-muted">{T.intro}</p>
      {byLot.size === 0 ? (
        <p className="text-body-sm text-ink-muted">{T.empty}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {[...byLot.values()].map((p) => {
            const lotId = p.lot!.id
            const pending = p.status === 'pending'
            return (
              <li key={lotId} className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="text-num-sm break-all text-ink">{lotId}</p>
                  <p className="text-body-sm text-ink-muted">{pending ? T.beatPendingHelp : T.outbidPlacedHelp}</p>
                </div>
                <Button variant="secondary" size="sm" loading={busyLot === lotId} onClick={() => bot(lotId)}>
                  {pending ? T.beatPending : T.outbidPlaced}
                </Button>
              </li>
            )
          })}
        </ul>
      )}
      <div aria-live="polite">{note && <p className="text-body-sm text-ink">{note}</p>}</div>
    </section>
  )
}
