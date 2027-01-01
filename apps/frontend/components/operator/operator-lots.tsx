'use client'

import { useState } from 'react'
import { Button } from '@/components/common/button'
import { Sheet } from '@/components/common/sheet'
import { QrSheet } from '@/components/qr/qr-sheet'
import { BidHistory, bidderName } from '@/components/lot/bid-history'
import { LotCard } from '@/components/lot/lot-card'
import { Skeleton } from '@/components/common/skeleton'
import { ApiError } from '@/lib/api/errors'
import { allocateLot, closeLot, listBids, type Bid, type Lot } from '@/lib/api/commerce'
import { FORMATS } from '@/lib/format-lang'
import { OPERATOR } from '@/lib/operator/strings'
import { SHARED } from '@/lib/strings/shared'

type Pending = { lot: Lot; kind: 'allocate' | 'close' }

const T = OPERATOR.lots
const { rupiahPerKg } = FORMATS.id

function failure(cause: unknown, kind: Pending['kind']): string {
  if (cause instanceof ApiError && cause.status === 409) return T.errors[kind]
  if (cause instanceof ApiError && cause.status === 403) return T.errors.forbidden
  if (cause instanceof ApiError && cause.status === 401) return T.errors.session
  if (cause instanceof ApiError && (cause.kind === 'offline' || cause.kind === 'timeout')) return T.errors.offline
  return T.errors.other
}

export function OperatorLots({ lots }: { lots: Lot[] }) {
  const [items, setItems] = useState(lots)
  const [pending, setPending] = useState<Pending | null>(null)
  // The bids behind the allocation dialog: the winner shown is the API's, not a guess.
  const [pendingBids, setPendingBids] = useState<Bid[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [outcome, setOutcome] = useState<Record<string, string>>({})
  const [qr, setQr] = useState<Lot | null>(null)
  const [monitored, setMonitored] = useState<Lot | null>(null)
  const [bids, setBids] = useState<Bid[] | null>(null)
  const closing = pending?.kind === 'close'
  const allocating = pending?.kind === 'allocate'

  const update = (id: string, patch: Partial<Lot>) =>
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...patch } : item)))

  // On demand, one lot at a time: this page lists many lots and most of their
  // histories are never opened.
  const openBids = async (lot: Lot) => {
    setMonitored(lot)
    setBids(null)
    try {
      setBids(await listBids(lot.id))
    } catch {
      setBids([])
    }
  }

  const ask = async (lot: Lot, kind: Pending['kind']) => {
    setPending({ lot, kind })
    setActionError('')
    setPendingBids(null)
    if (kind !== 'allocate') return
    try {
      setPendingBids(await listBids(lot.id))
    } catch {
      setPendingBids([])
    }
  }

  // Highest amount, earliest on a tie: the rule the API allocates by.
  const leading = pendingBids?.length
    ? [...pendingBids].sort(
        (a, b) => Number(b.amount_per_kg) - Number(a.amount_per_kg) || a.created_at.localeCompare(b.created_at)
      )[0]
    : null

  const confirm = async () => {
    if (!pending) return
    setBusy(true)
    setActionError('')
    try {
      if (pending.kind === 'close') {
        const closed = await closeLot(pending.lot.id)
        update(pending.lot.id, { status: closed.status })
        setPending(null)
        return
      }
      const result = await allocateLot(pending.lot.id)
      update(pending.lot.id, {
        status: 'allocated',
        allocated_buyer_id: result.allocated_buyer_id,
        current_highest_per_kg: result.current_highest_per_kg ?? pending.lot.current_highest_per_kg,
      })
      const amount = result.winning_amount_per_kg ?? result.current_highest_per_kg
      setOutcome((current) => ({
        ...current,
        [pending.lot.id]: T.allocated(
          result.winner_label ? bidderName(result.winner_label, 'id') : T.highestBidder,
          amount ? rupiahPerKg(Number(amount)) : ''
        ),
      }))
      setPending(null)
    } catch (cause) {
      setActionError(failure(cause, pending.kind))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      {/* The shell shows this title in the top bar. */}
      <h1 className="sr-only">{OPERATOR.nav.lots}</h1>
      {items.length === 0 ? (
        <p className="text-body-sm text-ink-muted">{T.empty}</p>
      ) : (
        // The same card grid buyers browse, so the operator sees each lot the
        // way it is listed, with its controls underneath.
        <ul className="grid grid-cols-1 gap-x-4 gap-y-8 sm:grid-cols-2 xl:grid-cols-3">
          {items.map((lot, index) => (
            <li key={lot.id} className="flex flex-col gap-3">
              <LotCard lot={lot} priority={index === 0} lang="id" />
              <p className="text-body-sm px-1 text-ink-muted">
                {T.status}: <span className="text-ink">{T.statuses[lot.status] ?? lot.status}</span> · {T.startingPrice}{' '}
                {rupiahPerKg(Number(lot.starting_price_per_kg))}
              </p>
              {outcome[lot.id] && <p className="text-body-sm px-1 text-ink">{outcome[lot.id]}</p>}
              <div className="flex flex-wrap gap-2">
                {lot.status === 'active' && (
                  <Button type="button" size="sm" onClick={() => ask(lot, 'close')}>
                    {T.close}
                  </Button>
                )}
                {lot.status === 'closed' && (
                  <Button type="button" size="sm" onClick={() => ask(lot, 'allocate')}>
                    {T.allocate}
                  </Button>
                )}
                <Button type="button" size="sm" variant="secondary" onClick={() => openBids(lot)}>
                  {T.bids}
                </Button>
                {/* Available at every status, not only once allocated. The QR
                    points at the public page for the lot, which an operator has
                    reason to show a buyer while the auction is still running. */}
                <Button type="button" size="sm" variant="secondary" onClick={() => setQr(lot)}>
                  {T.qr}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Sheet
        open={Boolean(pending)}
        onClose={() => {
          if (!busy) setPending(null)
        }}
        closeLabel={SHARED.id.shell.close}
        title={closing ? T.closeTitle : T.allocateTitle}
        footer={
          <div className="flex flex-col gap-2">
            {closing && (
              <Button block type="button" variant="secondary" disabled={busy} onClick={() => setPending(null)}>
                {T.keep}
              </Button>
            )}
            <Button
              block
              type="button"
              loading={busy}
              disabled={allocating && (pendingBids === null || pendingBids.length === 0)}
              onClick={confirm}
            >
              {closing ? T.close : T.allocate}
            </Button>
          </div>
        }
      >
        {closing && pending && (
          <p className="text-body text-ink">{T.closeBody}</p>
        )}
        {allocating && pending && (
          pendingBids === null ? (
            <Skeleton className="h-10 w-full" />
          ) : leading ? (
            <p className="text-body text-ink">
              {T.allocateBody(bidderName(leading.bidder, 'id'), rupiahPerKg(Number(leading.amount_per_kg)))}
            </p>
          ) : (
            <p className="text-body text-ink">{T.noBids}</p>
          )
        )}
        {actionError && <p className="text-body-sm mt-3 text-state-error">{actionError}</p>}
      </Sheet>
      <Sheet open={Boolean(monitored)} onClose={() => setMonitored(null)} title={T.history} closeLabel={SHARED.id.shell.close}>
        {bids === null ? (
          <div className="flex flex-col gap-2">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : (
          <BidHistory bids={bids} lang="id" />
        )}
      </Sheet>
      {qr && <QrSheet open onClose={() => setQr(null)} lot={qr} lang="id" />}
    </>
  )
}
