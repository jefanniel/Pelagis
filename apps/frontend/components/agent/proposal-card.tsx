'use client'

import { useState } from 'react'
import { Button } from '@/components/common/button'
import { useNow } from '@/components/lot/countdown'
import { kg, rp, speciesName, timeLeft, when } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { failureText } from '@/lib/agent/use-poll'
import { approveProposal, rejectProposal, type Decision, type Proposal } from '@/lib/api/agent'
import { ApiError } from '@/lib/api/errors'

const T = ID.proposal

/** Market price line (spec section 9): always with its source, or an honest "not enough data". */
function marketLine(p: Proposal): string {
  const b = p.benchmark
  if (b && b.source === 'pelagis_winning_prices' && b.median_per_kg) {
    return T.marketPrice(rp(b.median_per_kg), b.n, b.days ?? 30)
  }
  return T.marketInsufficient
}

function Freshness({ p }: { p: Proposal }) {
  const now = useNow()
  const lot = p.lot
  if (!lot) return null
  const left = now === null ? null : new Date(lot.auction_ends_at).getTime() - now
  const urgent = left !== null && left > 0 && left < 15 * 60_000
  return (
    <p className="text-body-sm text-ink-muted">
      {lot.landed_at ? T.landed(when(lot.landed_at)) : T.published(when(lot.published_at))},{' '}
      <time dateTime={lot.auction_ends_at} suppressHydrationWarning className={urgent ? 'font-medium text-state-warn' : ''}>
        {left === null ? '' : left <= 0 ? T.ended : T.endsIn(timeLeft(left))}
      </time>
      {lot.landing_point ? ` ${T.at(lot.landing_point)}` : ''}
    </p>
  )
}

/** What happened after the buyer decided, in words they can act on. */
function outcomeText(p: Proposal): { tone: 'ok' | 'bad' | 'neutral'; text: string } | null {
  switch (p.status) {
    case 'placed':
      return p.kind === 'substitute'
        ? { tone: 'ok', text: T.substituteAdded }
        : { tone: 'ok', text: `${T.placed(rp(p.total))}${p.lot?.i_am_leading ? ` ${T.youLead}.` : ''}` }
    case 'failed_recheck':
      return { tone: 'bad', text: `${T.failed}: ${p.failure?.message ?? p.failure?.code ?? ''}` }
    case 'rejected_by_user':
      return { tone: 'neutral', text: T.rejected }
    case 'expired':
      return { tone: 'neutral', text: T.expired }
    default:
      return null
  }
}

const TONE = { ok: 'text-state-live', bad: 'text-state-error', neutral: 'text-ink-muted' }

export interface ProposalCardProps {
  proposal: Proposal
  /** Called with the decision so the list can refresh; the card shows the outcome itself. */
  onDecided?: (decision: Decision) => void
}

/**
 * One proposal, laid out as spec section 9: kilos and species with the total
 * first, the market price with its source, freshness and time left, the
 * agent's reason, then the decision. The approve button always names the total.
 */
export function ProposalCard({ proposal, onDecided }: ProposalCardProps) {
  // Only the decision made on this card is kept. The prop is the latest poll:
  // once it shows the proposal decided, it wins, so a placed bid that was
  // since outbid stops saying the buyer leads.
  const [decided, setDecided] = useState<Proposal | null>(null)
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const p = proposal.status === 'pending' && decided?.id === proposal.id ? decided : proposal

  async function decide(action: 'approve' | 'reject') {
    setBusy(action)
    setError(null)
    try {
      const decision = await (action === 'approve' ? approveProposal(p.id) : rejectProposal(p.id))
      setDecided(decision.proposal)
      onDecided?.(decision)
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 409) setError(T.alreadyDecided)
      else setError(`${T.actionFailed} ${failureText(cause)}`)
    } finally {
      setBusy(null)
    }
  }

  const outcome = outcomeText(p)
  const isBid = p.kind === 'bid'

  return (
    <article className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-line bg-surface p-5">
      {isBid ? (
        <h3 className="text-h3 text-ink">
          {T.headline(kg(p.quantity_kg ?? 0), speciesName(p.lot?.species_id ?? ''), rp(p.total), rp(p.price_per_kg))}
        </h3>
      ) : (
        <h3 className="text-h3 text-ink">{T.substituteHeadline(speciesName(p.substitute_species_id ?? ''))}</h3>
      )}

      {isBid ? (
        <div className="flex flex-col gap-1">
          <p className="text-body-sm text-ink">{marketLine(p)}</p>
          {p.lot && (
            <p className="text-body-sm text-ink-muted">
              {p.lot.highest_per_kg ? T.highestNow(rp(p.lot.highest_per_kg)) : T.noBidsYet}
            </p>
          )}
          <Freshness p={p} />
        </div>
      ) : (
        <p className="text-body-sm text-ink-muted">{p.verified ? T.substituteVerified : T.substituteUnverified}</p>
      )}

      <div className="rounded-[var(--radius-input)] bg-bg-sunken px-3 py-2">
        <p className="text-label text-ink-muted">{T.reason}</p>
        <p className="text-body-sm text-ink">{p.reason}</p>
      </div>

      {p.status === 'pending' ? (
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button
            onClick={() => decide('approve')}
            loading={busy === 'approve'}
            disabled={busy !== null}
            block
            className="sm:w-auto"
          >
            {isBid ? T.approve(rp(p.total)) : T.approveSubstitute}
          </Button>
          <Button
            variant="secondary"
            onClick={() => decide('reject')}
            loading={busy === 'reject'}
            disabled={busy !== null}
            block
            className="sm:w-auto"
          >
            {T.skip}
          </Button>
        </div>
      ) : (
        <p className="text-label text-ink-muted">{T.status[p.status] ?? p.status}</p>
      )}

      <div aria-live="polite">
        {outcome && <p className={`text-body-sm font-medium ${TONE[outcome.tone]}`}>{outcome.text}</p>}
        {error && (
          <p role="alert" className="text-body-sm text-state-error">
            {error}
          </p>
        )}
      </div>
    </article>
  )
}
