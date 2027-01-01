'use client'

import Link from 'next/link'
import { Target } from '@phosphor-icons/react/dist/ssr'
import { EmptyState } from '@/components/common/empty-state'
import { AgentIcon, BudgetIcon, PlusIcon, ProposalIcon } from '@/components/common/icons'
import { Skeleton } from '@/components/common/skeleton'
import { count, rp } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { usePoll } from '@/lib/agent/use-poll'
import { listMandates, type Mandate } from '@/lib/api/agent'
import { LoadFailed, MandateCardsLoading } from './load-states'
import { CARD_GRID, MandateCard } from './mandate-card'
import { OUTLINE_LINK } from './parts'

const T = ID.mandates

/** The agent home: what the active mandates add up to, then the active mandates. */
export function MandateHome() {
  const { data, error, loading, reload } = usePoll<Mandate[]>(listMandates, 20_000)

  if (error && !data) return <LoadFailed title={T.loadFailed} reason={error} onRetry={() => void reload()} />
  const waiting = loading && !data
  const all = data ?? []
  const active = all.filter((m) => m.status === 'active')

  const facts = [
    { label: T.summary.budget, icon: BudgetIcon, value: rp(active.reduce((sum, m) => sum + Number(m.budget_total), 0)) },
    { label: T.summary.active, icon: AgentIcon, value: T.summary.mandates(count(active.length)) },
    {
      label: T.summary.waiting,
      icon: ProposalIcon,
      value: T.summary.proposals(count(all.reduce((sum, m) => sum + m.pending_proposals, 0))),
    },
  ]

  return (
    <div className="flex flex-col gap-8">
      <dl
        aria-busy={waiting || undefined}
        className="grid grid-cols-2 gap-x-6 gap-y-5 rounded-[var(--radius-card)] border border-line bg-surface p-5 lg:grid-cols-[2fr_1fr_1fr]"
      >
        {facts.map(({ label, icon: Icon, value }, i) => (
          <div key={label} className={i === 0 ? 'col-span-2 lg:col-span-1' : 'border-line lg:border-l lg:pl-6'}>
            <dt className="text-body-sm flex items-center gap-2 text-ink-muted">
              <Icon size={18} weight="fill" className="shrink-0 text-ink-faint" aria-hidden />
              {label}
            </dt>
            <dd className="text-h2 num mt-1 text-ink">{waiting ? <Skeleton className="h-7 w-28" /> : value}</dd>
          </div>
        ))}
      </dl>

      <section aria-labelledby="active-heading" className="flex flex-col gap-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 id="active-heading" className="text-h3 text-ink">
              {T.activeTitle}
            </h2>
            <p className="text-body-sm mt-1 max-w-[60ch] text-ink-muted">{T.intro}</p>
          </div>
          <Link href="/agent/new" className={OUTLINE_LINK}>
            {T.create}
            <PlusIcon size={16} aria-hidden />
          </Link>
        </div>

        {waiting ? (
          <MandateCardsLoading />
        ) : active.length > 0 ? (
          <div className={CARD_GRID}>
            {active.map((m) => (
              <MandateCard key={m.id} m={m} />
            ))}
          </div>
        ) : (
          <div className="rounded-[var(--radius-card)] border border-line bg-surface">
            <EmptyState
              icon={Target}
              message={all.length === 0 ? T.empty : T.noneActive}
              action={
                <Link
                  href={all.length === 0 ? '/agent/new' : '/agent/mandates'}
                  className="primary-fill text-body-sm inline-flex min-h-11 items-center rounded-full px-5 font-medium"
                >
                  {all.length === 0 ? T.create : T.openAll}
                </Link>
              }
            />
          </div>
        )}
      </section>
    </div>
  )
}
