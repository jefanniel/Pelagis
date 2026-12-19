'use client'

import Link from 'next/link'
import { Target } from '@phosphor-icons/react/dist/ssr'
import { EmptyState } from '@/components/common/empty-state'
import { kg, speciesName, whenWithDay } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { usePoll } from '@/lib/agent/use-poll'
import { listMandates, type Mandate } from '@/lib/api/agent'
import { CardsLoading, LoadFailed } from './load-states'

const T = ID.mandates

/** The buyer's mandates, newest first, each linking to its status page. */
export function MandateList() {
  const { data, error, loading, reload } = usePoll<Mandate[]>(listMandates, 20_000)

  if (loading && !data) return <CardsLoading />
  if (error && !data) return <LoadFailed title={T.loadFailed} reason={error} onRetry={() => void reload()} />
  if (!data || data.length === 0) {
    return (
      <div className="rounded-[var(--radius-card)] border border-line bg-surface">
        <EmptyState
          icon={Target}
          message={T.empty}
          action={
            <Link
              href="/agent/new"
              className="text-body-sm inline-flex h-11 items-center rounded-full bg-accent px-5 font-medium text-accent-ink hover:brightness-105"
            >
              {T.create}
            </Link>
          }
        />
      </div>
    )
  }

  return (
    <ul className="flex flex-col gap-3">
      {data.map((m) => (
        <li key={m.id}>
          <Link
            href={`/agent/${encodeURIComponent(m.id)}`}
            className="flex flex-col gap-1 rounded-[var(--radius-card)] border border-line bg-surface p-5 transition-colors hover:border-line-strong"
          >
            <span className="flex items-baseline justify-between gap-3">
              <span className="text-h3 text-ink">{T.card(kg(m.target_kg), speciesName(m.species_id))}</span>
              <span className="text-label shrink-0 text-ink-muted">{T.status[m.status] ?? m.status}</span>
            </span>
            <span className="text-body-sm text-ink-muted">{T.deadline(whenWithDay(m.deadline))}</span>
            {m.pending_proposals > 0 && (
              <span className="text-body-sm font-medium text-accent">{T.pending(m.pending_proposals)}</span>
            )}
          </Link>
        </li>
      ))}
    </ul>
  )
}
