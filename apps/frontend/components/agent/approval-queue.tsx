'use client'

import Link from 'next/link'
import { useCallback, useState } from 'react'
import { Tray } from '@phosphor-icons/react/dist/ssr'
import { Button } from '@/components/common/button'
import { EmptyState } from '@/components/common/empty-state'
import { rp } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { failureText, usePoll } from '@/lib/agent/use-poll'
import { approveBatch, listProposals, type Decision, type Proposal } from '@/lib/api/agent'
import { CardsLoading, LoadFailed } from './load-states'
import { ProposalCard } from './proposal-card'

const T = ID.queue
const POLL_MS = 15_000
/** The most `POST /bid-proposals/approve-batch` takes in one request. */
const BATCH_LIMIT = 20

export interface ApprovalQueueProps {
  /** Only this mandate's proposals; omitted on the all-mandates queue. */
  mandateId?: string
  /** Called after any decision, so the page can refresh its own numbers. */
  onChange?: () => void
}

/**
 * The approval queue: pending proposals, soonest auction end first (the API
 * orders them). Proposals decided on this screen stay in view below with their
 * outcome, so a failed recheck is read where it happened instead of vanishing.
 */
export function ApprovalQueue({ mandateId, onChange }: ApprovalQueueProps) {
  const fetcher = useCallback(() => listProposals({ status: 'pending', mandateId }), [mandateId])
  const { data, error, loading, reload } = usePoll<Proposal[]>(fetcher, POLL_MS)
  const [decided, setDecided] = useState<Proposal[]>([])
  const [batchBusy, setBatchBusy] = useState(false)
  const [batchNote, setBatchNote] = useState<string | null>(null)

  const remember = useCallback(
    (decision: Decision) => {
      setDecided((list) => [decision.proposal, ...list.filter((p) => p.id !== decision.proposal.id)])
      void reload()
      onChange?.()
    },
    [reload, onChange]
  )

  const decidedIds = new Set(decided.map((p) => p.id))
  const pending = (data ?? []).filter((p) => !decidedIds.has(p.id))
  const bids = pending.filter((p) => p.kind === 'bid')
  const batchTotal = bids.reduce((sum, p) => sum + Number(p.total ?? 0), 0)

  async function approveAll() {
    setBatchBusy(true)
    setBatchNote(null)
    const ids = bids.map((p) => p.id)
    let placed = 0
    let failed = 0
    try {
      // In groups the API accepts. Each group is decided before the next is
      // sent, so a failure part-way still shows what was placed.
      for (let start = 0; start < ids.length; start += BATCH_LIMIT) {
        const result = await approveBatch(ids.slice(start, start + BATCH_LIMIT))
        const outcomes = result.results.flatMap((r) => ('proposal' in r ? [r.proposal] : []))
        setDecided((list) => [...outcomes, ...list.filter((p) => !outcomes.some((o) => o.id === p.id))])
        placed += result.placed
        failed += result.failed
      }
      setBatchNote(T.batchDone(placed, failed))
    } catch (cause) {
      const done = placed + failed > 0 ? `${T.batchDone(placed, failed)} ` : ''
      setBatchNote(`${done}${ID.proposal.actionFailed} ${failureText(cause)}`)
    } finally {
      setBatchBusy(false)
      void reload()
      onChange?.()
    }
  }

  if (loading && !data) return <CardsLoading />
  if (error && !data) return <LoadFailed title={T.loadFailed} reason={error} onRetry={() => void reload()} />

  return (
    <div className="flex flex-col gap-4">
      {pending.length === 0 && decided.length === 0 ? (
        <div className="rounded-[var(--radius-card)] border border-line bg-surface">
          <EmptyState
            icon={Tray}
            message={T.empty}
            action={
              mandateId ? undefined : (
                <Link href="/agent" className="text-body-sm min-h-11 inline-flex items-center text-ink underline underline-offset-4">
                  {T.emptyAction}
                </Link>
              )
            }
          />
        </div>
      ) : null}

      {bids.length > 1 && (
        <div className="flex flex-col gap-2">
          <Button onClick={approveAll} loading={batchBusy} block className="sm:w-auto sm:self-start">
            {T.approveAll(bids.length, rp(batchTotal))}
          </Button>
        </div>
      )}
      <div aria-live="polite">{batchNote && <p className="text-body-sm text-ink">{batchNote}</p>}</div>

      {pending.map((p) => (
        <ProposalCard key={p.id} proposal={p} onDecided={remember} />
      ))}

      {decided.length > 0 && (
        <section className="mt-4 flex flex-col gap-3" aria-labelledby="decided-heading">
          <h2 id="decided-heading" className="text-h3 text-ink">
            {T.decidedTitle}
          </h2>
          {decided.map((p) => (
            <ProposalCard key={p.id} proposal={p} />
          ))}
        </section>
      )}
    </div>
  )
}
