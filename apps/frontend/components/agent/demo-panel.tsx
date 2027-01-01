'use client'

import { useRouter } from 'next/navigation'
import { useCallback, useState } from 'react'
import { Button } from '@/components/common/button'
import { Sheet } from '@/components/common/sheet'
import { lotName, rp } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { failureText, usePoll } from '@/lib/agent/use-poll'
import { demoOutbid, demoReset, listProposals, type Proposal } from '@/lib/api/agent'
import { ApiError } from '@/lib/api/errors'

const T = ID.demo

/**
 * Demo controls. `botControls` (demo mode, live mandate; spec section 15): a bot buyer
 * bids on a lot of this mandate, to stage "outbid, the agent re-plans" on a
 * placed bid and "beaten to it, the recheck fails" on a pending one. `reset`
 * (PELAGIS_DEMO_DATA): put the whole demo back to its seed state. Both
 * endpoints 404 when their setting is off.
 */
export function DemoPanel({
  mandateId,
  onChange,
  botControls = true,
  reset = false,
}: {
  mandateId: string
  onChange: () => void
  botControls?: boolean
  reset?: boolean
}) {
  const router = useRouter()
  const fetcher = useCallback(() => listProposals({ mandateId }), [mandateId])
  const { data, reload } = usePoll<Proposal[]>(fetcher, 10_000)
  const [busyLot, setBusyLot] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [confirmReset, setConfirmReset] = useState(false)
  const [resetting, setResetting] = useState(false)

  // One button per lot. A pending proposal wins over a placed one: after the
  // agent re-bids an outbid lot, the new pending usulan is the one to beat.
  const byLot = new Map<string, Proposal>()
  for (const p of data ?? []) {
    if (p.kind !== 'bid' || !p.lot || (p.status !== 'pending' && p.status !== 'placed')) continue
    const seen = byLot.get(p.lot.id)
    if (!seen || (seen.status === 'placed' && p.status === 'pending')) byLot.set(p.lot.id, p)
  }

  async function bot(lotId: string, name: string) {
    setBusyLot(lotId)
    setNote(null)
    try {
      const result = await demoOutbid(lotId)
      setNote(T.done(name, rp(result.amount_per_kg)))
      void reload()
      onChange()
    } catch (cause) {
      setNote(`${T.failed} ${failureText(cause)}`)
    } finally {
      setBusyLot(null)
    }
  }

  async function resetDemo() {
    setResetting(true)
    setNote(null)
    try {
      await demoReset()
      // This mandate no longer exists after a reset.
      router.push('/agent')
    } catch (cause) {
      setConfirmReset(false)
      setNote(cause instanceof ApiError && cause.status === 429 ? T.resetTooSoon : `${T.resetFailed} ${failureText(cause)}`)
    } finally {
      setResetting(false)
    }
  }

  return (
    <section
      aria-labelledby="demo-heading"
      className="flex min-w-0 flex-col gap-3 rounded-[var(--radius-card)] border border-dashed border-line-strong p-4 sm:p-5"
    >
      <h2 id="demo-heading" className="text-h3 text-ink">
        {T.title}
      </h2>
      {botControls && <p className="text-body-sm text-ink-muted">{T.intro}</p>}
      {!botControls ? null : byLot.size === 0 ? (
        <p className="text-body-sm text-ink-muted">{T.empty}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {[...byLot.values()].map((p) => {
            const lotId = p.lot!.id
            const name = lotName({ ...p.lot!, quantity_kg: p.quantity_kg ?? 0 })
            const pending = p.status === 'pending'
            return (
              <li key={lotId} className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between lg:max-xl:flex-col lg:max-xl:items-stretch">
                <div className="min-w-0">
                  <p className="text-body-sm text-ink">{name}</p>
                  <p className="text-body-sm text-ink-muted">{pending ? T.beatPendingHelp : T.outbidPlacedHelp}</p>
                </div>
                <Button variant="secondary" size="sm" loading={busyLot === lotId} onClick={() => bot(lotId, name)}>
                  {pending ? T.beatPending : T.outbidPlaced}
                </Button>
              </li>
            )
          })}
        </ul>
      )}
      {reset && (
        <div className="flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-body-sm text-ink-muted">{T.resetHelp}</p>
          <Button variant="secondary" size="sm" onClick={() => setConfirmReset(true)}>
            {T.reset}
          </Button>
        </div>
      )}
      <div aria-live="polite">{note && <p className="text-body-sm text-ink">{note}</p>}</div>
      <Sheet
        open={confirmReset}
        onClose={() => setConfirmReset(false)}
        title={T.resetTitle}
        variant="modal"
        closeLabel={ID.common.close}
        footer={
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Button variant="secondary" onClick={() => setConfirmReset(false)}>
              {ID.common.cancel}
            </Button>
            <Button variant="danger-fill" loading={resetting} onClick={resetDemo}>
              {T.resetConfirm}
            </Button>
          </div>
        }
      >
        <p className="text-body max-w-[26rem] text-ink">{T.resetBody}</p>
      </Sheet>
    </section>
  )
}
