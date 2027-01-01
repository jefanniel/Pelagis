'use client'

import Link from 'next/link'
import { useCallback, useState } from 'react'
import { Button } from '@/components/common/button'
import { EmptyState } from '@/components/common/empty-state'
import { NoProposalIcon } from '@/components/common/icons'
import { kg, rp, speciesName, whenWithDay } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { failureText, usePoll } from '@/lib/agent/use-poll'
import { approveBatch, listProposals, type Decision, type Mandate, type Proposal } from '@/lib/api/agent'
import { CardsLoading, LoadFailed } from './load-states'
import { MandateTag, SpeciesThumb } from './parts'
import { ProposalCard } from './proposal-card'

const T = ID.queue
const POLL_MS = 15_000
/** The most `POST /bid-proposals/approve-batch` takes in one request. */
const BATCH_LIMIT = 20

export interface ApprovalQueueProps {
  /** Only this mandate's proposals; omitted on the all-mandates queue. */
  mandateId?: string
  /** Headings for the all-mandates queue; proposals of one mandate go under it. */
  mandates?: Mandate[]
  /** Called after any decision, so the page can refresh its own numbers. */
  onChange?: () => void
}

/**
 * The approval queue: pending proposals, soonest auction end first (the API
 * orders them). Proposals decided on this screen stay in view below with their
 * outcome, so a failed recheck is read where it happened instead of vanishing.
 */
export function ApprovalQueue({ mandateId, mandates, onChange }: ApprovalQueueProps) {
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

  // Side by side on the full-width page; one column in the mandate's side panel.
  const grid = mandateId ? 'flex flex-col gap-4' : 'grid grid-cols-1 items-start gap-4 md:grid-cols-2 2xl:grid-cols-3'
  // Grouped in the order of the queue, so the soonest auction end still comes first.
  const groups = [...new Set(pending.map((p) => p.mandate_id))].map((id) => ({
    id,
    mandate: mandates?.find((m) => m.id === id),
    items: pending.filter((p) => p.mandate_id === id),
  }))

  if (loading && !data) return <CardsLoading className={grid} />
  if (error && !data) return <LoadFailed title={T.loadFailed} reason={error} onRetry={() => void reload()} />

  return (
    <div className="flex flex-col gap-4">
      {pending.length === 0 && decided.length === 0 ? (
        <div className="rounded-[var(--radius-card)] border border-line bg-surface">
          <EmptyState
            icon={NoProposalIcon}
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
          <Button variant="outline" onClick={approveAll} loading={batchBusy} block className={mandateId ? '' : 'sm:w-auto sm:self-start'}>
            {T.approveAll(bids.length, rp(batchTotal))}
          </Button>
        </div>
      )}
      <div aria-live="polite" className="empty:-mt-4">{batchNote && <p className="text-body-sm text-ink">{batchNote}</p>}</div>

      {groups.map(({ id, mandate, items }) => (
        <section key={id} aria-labelledby={mandate ? `for-${id}` : undefined} className="flex flex-col gap-4">
          {mandate && (
            <div className="flex flex-wrap items-center gap-3">
              <SpeciesThumb speciesId={mandate.species_id} />
              <div className="min-w-0 flex-1">
                <h2 id={`for-${id}`} className="text-body font-medium text-ink">
                  {ID.mandates.card(kg(mandate.target_kg), speciesName(mandate.species_id))}
                </h2>
                <p className="text-body-sm text-ink-muted">
                  {T.proposals(items.length)} · {ID.mandates.deadline(whenWithDay(mandate.deadline))}
                </p>
              </div>
              <MandateTag status={mandate.status} />
              <Link
                href={`/agent/${encodeURIComponent(id)}`}
                className="text-body-sm inline-flex min-h-11 items-center px-1 font-medium text-accent-bright hover:underline"
              >
                {T.openMandate}
              </Link>
            </div>
          )}
          <div className={grid}>
            {items.map((p) => (
              <ProposalCard key={p.id} proposal={p} onDecided={remember} />
            ))}
          </div>
        </section>
      ))}

      {decided.length > 0 && (
        <section className="mt-4 flex flex-col gap-3" aria-labelledby="decided-heading">
          <h2 id="decided-heading" className="text-h3 text-ink">
            {T.decidedTitle}
          </h2>
          <div className={grid}>
            {decided.map((p) => (
              <ProposalCard key={p.id} proposal={p} />
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
