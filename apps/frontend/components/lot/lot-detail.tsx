'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { QrCode, Trophy } from '@phosphor-icons/react/dist/ssr'
import { KnowledgeCardView } from '@/components/fish/knowledge-card'
import { ReviewsRatings } from '@/components/fish/reviews-ratings'
import { SpeciesArt } from '@/components/fish/species-art'
import { SpeciesHeader } from '@/components/fish/species-header'
import { Button } from '@/components/common/button'
import { Field } from '@/components/common/field'
import { Sheet } from '@/components/common/sheet'
import { ReviewForm } from '@/components/buyer/review-form'
import { QrSheet } from '@/components/qr/qr-sheet'
import { MatchReasons } from '@/components/lot/match-reasons'
import { BidHistory } from '@/components/lot/bid-history'
import { Countdown, useNow } from '@/components/lot/countdown'
import { ApiError } from '@/lib/api/errors'
import {
  getLot,
  listBids,
  lotPhotoUrl,
  placeBid,
  type Bid,
  type Lot,
  type Review,
} from '@/lib/api/commerce'
import { BUYER } from '@/lib/buyer/strings'
import { FORMATS } from '@/lib/format-lang'
import { Z } from '@/lib/z'
import type { components } from '@/lib/api/schema'
import type { KnowledgeCard } from '@/lib/api/fish'

const T = BUYER.lot
const { kilograms, rupiah, rupiahPerKg } = FORMATS.id

type Reason = components['schemas']['MatchReasonResponse']

/** Rupiah per kg the form adds to the highest bid when it suggests a price. A
 *  suggestion only: the rule is "more than the highest", with no minimum step. */
const BID_INCREMENT = 1000
/** How often a live lot re-reads its price and bids. */
const POLL_MS = 5000

export function LotDetail({
  lot: initialLot,
  card,
  reasons,
  reviews,
  bids = [],
  canReview = false,
  viewer = 'guest',
  photoUrl,
}: {
  lot: Lot
  /** Null when the lot has no readable card; shown as missing, never as verified. */
  card: KnowledgeCard | null
  reasons: Reason[]
  reviews: Review[]
  /** Newest last or first: BidHistory orders them. */
  bids?: Bid[]
  /** Only the buyer holding the allocation may write one, or print its QR card. */
  canReview?: boolean
  /** Who is looking: only a buyer can bid; a guest is asked to sign in first. */
  viewer?: 'buyer' | 'operator' | 'guest'
  /** A real photograph when one exists. Falls back to the species composition. */
  photoUrl?: string
}) {
  const [lot, setLot] = useState(initialLot)
  const [history, setHistory] = useState(bids)
  const [posted, setPosted] = useState<Review[]>([])
  const [amount, setAmount] = useState('')
  const [sheetOpen, setSheetOpen] = useState(false)
  const [qrOpen, setQrOpen] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const now = useNow()

  const label = lot.species_id.replace('species_', '')
  const starting = Number(lot.starting_price_per_kg)
  const highest = lot.current_highest_per_kg == null ? null : Number(lot.current_highest_per_kg)
  // The first bid may equal the starting price; every later one must beat the
  // highest, by any amount.
  const suggestedBid = highest === null ? starting : highest + BID_INCREMENT
  // The clock closes bidding the moment the countdown reaches zero, before the
  // next poll brings the server's "closed". Null on the server render.
  const timeUp = now !== null && now >= new Date(lot.auction_ends_at).getTime()
  const live = lot.status === 'active' && !timeUp
  const won = lot.won_by_you === true || canReview

  const refresh = useCallback(async (): Promise<Lot | null> => {
    try {
      const [nextLot, nextBids] = await Promise.all([getLot(initialLot.id), listBids(initialLot.id)])
      setLot(nextLot)
      setHistory(nextBids)
      return nextLot
    } catch {
      // A missed poll keeps the last known state; the next one tries again.
      return null
    }
  }, [initialLot.id])

  // Poll while the server still says active. Once the end passes, the next
  // read comes back closed (the API closes on read) and polling stops.
  useEffect(() => {
    if (lot.status !== 'active') return
    const id = setInterval(() => void refresh(), POLL_MS)
    return () => clearInterval(id)
  }, [lot.status, refresh])

  const openBid = () => {
    setAmount(String(suggestedBid))
    setError('')
    setSheetOpen(true)
  }

  const submit = async () => {
    const value = Number(amount)
    if (!amount.trim() || !Number.isFinite(value) || value <= 0) {
      setError(T.errors.required)
      return
    }
    if (highest === null ? value < starting : value <= highest) {
      setError(highest === null ? T.errors.firstMin(rupiahPerKg(starting)) : T.errors.notAbove(rupiahPerKg(highest)))
      return
    }
    setBusy(true)
    setError('')
    try {
      const bid = await placeBid(lot.id, String(value))
      setHistory((current) => [bid, ...current.filter((item) => item.id !== bid.id)])
      setLot((current) => ({ ...current, current_highest_per_kg: bid.amount_per_kg }))
      setSheetOpen(false)
      void refresh()
    } catch (cause) {
      if (cause instanceof ApiError && cause.kind === 'outbid') {
        // Someone bid first (or the amount was under the starting price).
        // Re-read, then suggest a price that would win now.
        const next = await refresh()
        const nextHighest = next?.current_highest_per_kg == null ? null : Number(next.current_highest_per_kg)
        setAmount(String(nextHighest === null ? starting : nextHighest + BID_INCREMENT))
        setError(
          nextHighest === null
            ? T.errors.firstMin(rupiahPerKg(starting))
            : T.errors.outbid(rupiahPerKg(nextHighest))
        )
      } else if (cause instanceof ApiError && cause.status === 409) {
        void refresh()
        setError(T.errors.ended)
      } else if (cause instanceof ApiError && cause.status === 401) {
        setError(T.errors.signedOut)
      } else if (cause instanceof ApiError && cause.status === 403) {
        setError(T.errors.notBuyer)
      } else if (cause instanceof ApiError && cause.status === 422) {
        setError(T.errors.invalid)
      } else if (cause instanceof ApiError && (cause.kind === 'offline' || cause.kind === 'timeout')) {
        setError(T.errors.offline)
      } else {
        setError(T.errors.failed)
      }
    } finally {
      setBusy(false)
    }
  }

  const finalPrice = highest === null ? null : rupiahPerKg(highest)
  const actions = live ? (
    <>
      <div className="min-w-0">
        <p className="text-label text-ink-muted">{highest === null ? T.startingPrice : T.highestBid}</p>
        <p className="text-num-lg tabular-nums text-ink">{rupiahPerKg(highest ?? starting)}</p>
        <p className="text-body-sm text-ink-muted">
          {T.timeLeft} <Countdown endsAt={lot.auction_ends_at} lang="id" />
        </p>
      </div>
      {viewer === 'buyer' ? (
        <Button type="button" onClick={openBid}>
          {T.placeBid}
        </Button>
      ) : viewer === 'guest' ? (
        // Anyone can read a lot; bidding needs a buyer account.
        // The long label gets its own row on a phone, clear of the price.
        <Link href={`/account?next=${encodeURIComponent(`/marketplace/${lot.id}`)}`} className="w-full sm:w-auto">
          <Button type="button" block>
            {T.signInToBid}
          </Button>
        </Link>
      ) : null}
    </>
  ) : lot.status === 'allocated' && won ? (
    <div className="flex items-center gap-3">
      <Trophy size={24} weight="fill" className="shrink-0 text-accent-bright" aria-hidden />
      <div>
        <p className="text-h3 text-ink">{T.won}</p>
        {finalPrice && <p className="text-body-sm text-ink-muted">{T.winningBid(finalPrice)}</p>}
      </div>
    </div>
  ) : lot.status === 'allocated' ? (
    <div>
      <p className="text-h3 text-ink">{T.sold}</p>
      <p className="text-body-sm text-ink-muted">{T.soldBody(finalPrice)}</p>
    </div>
  ) : (
    <div>
      <p className="text-h3 text-ink">{T.ended}</p>
      <p className="text-body-sm text-ink-muted">{T.endedBody(finalPrice)}</p>
    </div>
  )

  return (
    <div lang="id" data-page="lot-detail" className="mx-auto flex w-full max-w-[720px] flex-col gap-6 px-4 pb-40 lg:pb-8">
      <SpeciesHeader label={label} verified lang="id" />
      {reasons.length > 0 && <MatchReasons reasons={reasons} lang="id" />}
      {(photoUrl ?? lotPhotoUrl(lot)) ? (
        // eslint-disable-next-line @next/next/no-img-element -- served by the API, another origin
        <img src={photoUrl ?? lotPhotoUrl(lot)} alt={BUYER.common.catchPhoto} className="aspect-[4/3] w-full rounded-[var(--radius-card)] object-cover" />
      ) : (
        <SpeciesArt label={label} className="aspect-[4/3] w-full rounded-[var(--radius-card)]" lang="id" />
      )}
      <dl className="grid grid-cols-2 gap-3">
        <div>
          <dt className="text-label text-ink-muted">{T.quantity}</dt>
          <dd className="text-num-sm tabular-nums text-ink">{kilograms(Number(lot.quantity_kg))}</dd>
        </div>
        <div>
          <dt className="text-label text-ink-muted">{T.startingPrice}</dt>
          <dd className="text-num-sm tabular-nums text-ink">{rupiahPerKg(starting)}</dd>
        </div>
        {lot.batch_size > 1 && (
          <div>
            <dt className="text-label text-ink-muted">{T.batch}</dt>
            <dd className="text-num-sm tabular-nums text-ink">
              {T.batchOf(lot.batch_index, lot.batch_size)}
            </dd>
          </div>
        )}
      </dl>
      <div className="hidden items-center justify-between gap-3 rounded-[var(--radius-card)] border border-line px-5 py-4 lg:flex">
        {actions}
      </div>
      {won && (
        // Winning the lot is what grants the card: the restaurant prints it for
        // its diners, and the code opens this fish in Pelagis.
        <section className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-line px-5 py-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-h3 text-ink">{T.qrTitle}</h2>
            <p className="text-body-sm mt-1 max-w-[52ch] text-ink-muted">{T.qrBody}</p>
          </div>
          <Button type="button" icon={<QrCode size={18} />} onClick={() => setQrOpen(true)}>
            {T.openQr}
          </Button>
        </section>
      )}
      {card ? (
        <KnowledgeCardView card={card} label={label} lang="id" />
      ) : (
        <section className="rounded-[var(--radius-card)] bg-surface px-5 py-5">
          <h2 className="text-body-sm text-ink-muted">{T.cardMissing}</h2>
          <p className="text-body-sm mt-1 text-ink-muted">{T.cardMissingBody}</p>
        </section>
      )}
      <ReviewsRatings reviews={[...posted, ...reviews]} lang="id" />
      <section className="flex flex-col gap-3">
        <div className="flex items-baseline justify-between gap-3">
          <h2 className="text-h3 text-ink">{T.history}</h2>
          {live && <p className="text-body-sm text-ink-muted">{T.historyLive}</p>}
        </div>
        <BidHistory bids={history} lang="id" />
      </section>
      {won && <ReviewForm lotId={lot.id} onSubmitted={(review) => setPosted((current) => [review, ...current])} />}

      {/* The same actions twice: a bar pinned to the bottom on a phone, and a
          panel under the lot facts on a wide screen, where the bar was hidden
          and left no way to bid or to sign in to bid. */}
      <div
        className="fixed inset-x-0 bottom-0 flex flex-wrap items-center sm:flex-nowrap justify-between gap-3 border-t border-line bg-surface px-4 py-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] lg:hidden"
        style={{ zIndex: Z.actionBar }}
      >
        {actions}
      </div>

      <Sheet
        // Closes itself when the auction ends under it.
        open={sheetOpen && live}
        onClose={() => setSheetOpen(false)}
        title={T.placeBid}
        closeLabel={BUYER.common.close}
        footer={
          <Button block type="button" loading={busy} loadingLabel={BUYER.common.loading} onClick={submit}>
            {T.placeBid}
          </Button>
        }
      >
        <Field
          label={T.pricePerKg}
          prefix="Rp"
          inputMode="numeric"
          value={amount}
          onChange={(event) => setAmount(event.target.value.replace(/[^\d]/g, ''))}
          helper={
            highest === null
              ? T.firstBidHelp(rupiah(starting))
              : T.nextBidHelp(rupiahPerKg(highest))
          }
          error={error || undefined}
        />
      </Sheet>
      {qrOpen && (
        <QrSheet
          open
          onClose={() => setQrOpen(false)}
          lot={lot}
          card={card && card.common_name ? card : null}
          lang="id"
        />
      )}
    </div>
  )
}
