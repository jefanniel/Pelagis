'use client'

import Link from 'next/link'
import { Target } from '@phosphor-icons/react/dist/ssr'
import { EmptyState } from '@/components/common/empty-state'
import { PlusIcon } from '@/components/common/icons'
import { ID } from '@/lib/agent/strings'
import { usePoll } from '@/lib/agent/use-poll'
import { listMandates, type Mandate } from '@/lib/api/agent'
import { LoadFailed, MandateCardsLoading } from './load-states'
import { CARD_GRID, MandateCard } from './mandate-card'
import { chipClass, ChipRow, OUTLINE_LINK, PageHead } from './parts'

const T = ID.mandates

/** The filters, by their value in `?status=`. A passed deadline counts as finished; a draft shows under Semua only. */
const FILTERS = [
  { key: 'semua', label: T.filters.all, statuses: null },
  { key: 'aktif', label: T.filters.active, statuses: ['active'] },
  { key: 'dijeda', label: T.filters.paused, statuses: ['paused'] },
  { key: 'selesai', label: T.filters.done, statuses: ['completed', 'expired'] },
  { key: 'dibatalkan', label: T.filters.cancelled, statuses: ['cancelled'] },
] as const

/** Every mandate of the buyer, newest first. The filter lives in the URL, so Back returns to it. */
export function MandateList({ filter }: { filter?: string }) {
  const { data, error, loading, reload } = usePoll<Mandate[]>(listMandates, 20_000)
  const open = FILTERS.find((f) => f.key === filter) ?? FILTERS[0]
  const pick = (f: (typeof FILTERS)[number]) =>
    (data ?? []).filter((m) => f.statuses === null || (f.statuses as readonly string[]).includes(m.status))
  const shown = pick(open)

  return (
    <div className="flex flex-col gap-5">
      <h1 className="sr-only">{T.listTitle}</h1>
      <PageHead title={data ? `${T.listTitle} (${data.length})` : T.listTitle} />
      {error && !data ? (
        <LoadFailed title={T.loadFailed} reason={error} onRetry={() => void reload()} />
      ) : (
        <>
          <div className="flex flex-col-reverse gap-4 sm:flex-row sm:items-center sm:justify-between">
            <ChipRow label={T.filters.label} active={open.key}>
              {FILTERS.map((f) => (
                <Link
                  key={f.key}
                  href={f.key === 'semua' ? '/agent/mandates' : `/agent/mandates?status=${f.key}`}
                  replace
                  scroll={false}
                  aria-current={f.key === open.key ? 'true' : undefined}
                  className={chipClass(f.key === open.key)}
                >
                  {data ? `${f.label} (${pick(f).length})` : f.label}
                </Link>
              ))}
            </ChipRow>
            <Link href="/agent/new" className={OUTLINE_LINK}>
              {T.create}
              <PlusIcon size={16} aria-hidden />
            </Link>
          </div>

          {loading && !data ? (
            <MandateCardsLoading />
          ) : shown.length > 0 ? (
            <div className={CARD_GRID}>
              {shown.map((m) => (
                <MandateCard key={m.id} m={m} />
              ))}
            </div>
          ) : (
            <div className="rounded-[var(--radius-card)] border border-line bg-surface">
              <EmptyState icon={Target} message={open.statuses === null ? T.empty : T.emptyFilter} />
            </div>
          )}
        </>
      )}
    </div>
  )
}
