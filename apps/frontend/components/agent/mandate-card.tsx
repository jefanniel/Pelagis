import Link from 'next/link'
import { ClipboardText } from '@phosphor-icons/react/dist/ssr'
import { kg, rp, speciesName, whenWithDay } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import type { Mandate } from '@/lib/api/agent'
import { MandateTag, Rule, SpeciesThumb } from './parts'

const T = ID.mandates

/** One mandate in a list. The bar shows kilos won and nothing else. */
export function MandateCard({ m }: { m: Mandate }) {
  const href = `/agent/${encodeURIComponent(m.id)}`
  const name = T.card(kg(m.target_kg), speciesName(m.species_id))
  const live = m.status === 'active' || m.status === 'paused'
  const won = Number(m.progress.kg_won)
  const share = Math.min(100, (won / (Number(m.target_kg) || 1)) * 100)

  return (
    <article className="flex flex-col rounded-[var(--radius-card)] border border-line bg-surface-raised">
      {live &&
        (m.pending_proposals > 0 ? (
          <Link
            href={`${href}?tab=antrean`}
            className="primary-fill text-body-sm flex min-h-11 items-center gap-2 rounded-t-[calc(var(--radius-card)-1px)] px-4 font-medium hover:brightness-110"
          >
            <ClipboardText size={18} weight="fill" className="shrink-0" aria-hidden />
            <span className="min-w-0 flex-1">{T.pending(m.pending_proposals)}</span>
            {T.review}
          </Link>
        ) : (
          <p className="text-body-sm flex min-h-11 items-center gap-2 px-4 text-ink-muted">
            <ClipboardText size={18} weight="fill" className="shrink-0 text-ink-faint" aria-hidden />
            {T.noPending}
          </p>
        ))}

      <div className="flex flex-1 flex-col gap-4 rounded-[calc(var(--radius-card)-1px)] bg-bg p-4">
        <div className="flex items-start gap-3">
          <SpeciesThumb speciesId={m.species_id} />
          <div className="min-w-0 flex-1">
            <h3 className="text-body font-medium text-ink">{name}</h3>
            <p className="text-body-sm text-ink-muted">{T.deadline(whenWithDay(m.deadline))}</p>
          </div>
          <MandateTag status={m.status} />
        </div>

        <div className="flex flex-col gap-2">
          <div className="h-1.5 overflow-hidden rounded-full bg-line-strong" aria-hidden>
            <div className="h-full rounded-full bg-accent" style={{ width: `${share}%` }} />
          </div>
          <p className="text-body-sm num flex justify-between gap-3">
            <span className="text-ink">{T.won(kg(won))}</span>
            <span className="text-ink-muted">{ID.status.ofTarget(kg(m.target_kg))}</span>
          </p>
        </div>

        <Rule className="mt-auto" />
        <div className="flex items-end justify-between gap-3">
          <dl>
            <dt className="text-label text-ink-muted">{ID.create.budget}</dt>
            <dd className="text-body num font-medium text-ink">{rp(m.budget_total)}</dd>
          </dl>
          <Link
            href={href}
            className="text-body-sm inline-flex min-h-11 items-center rounded-full border border-ink-muted px-5 font-medium text-ink hover:bg-bg-sunken"
          >
            {T.detail}
            <span className="sr-only"> {name}</span>
          </Link>
        </div>
      </div>
    </article>
  )
}

export const CARD_GRID = 'grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3'
