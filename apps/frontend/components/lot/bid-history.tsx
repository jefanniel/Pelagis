import { FORMATS } from '@/lib/format-lang'
import { SHARED, type Lang } from '@/lib/strings/shared'
import type { Bid } from '@/lib/api/commerce'

/** The API's "Bidder 2" in the page's language. */
export function bidderName(label: string, lang: Lang): string {
  const number = /^Bidder (\d+)$/.exec(label)?.[1]
  return number ? SHARED[lang].bids.bidder(number) : label
}

/** Who bid, for the lot's operator: the demo's bots by name, anyone else by id. */
function buyerName(id: string, lang: Lang): string {
  const bot = /^buyer_bot_(\d+|demo)$/.exec(id)?.[1]
  return bot ? SHARED[lang].bids.demoBot(bot === 'demo' ? '' : bot) : id
}

/** The API's "Bidder 2" or "You", in the page's language. */
function bidderLabel(bid: Bid, lang: Lang): string {
  return bid.is_you ? SHARED[lang].bids.you : bidderName(bid.bidder, lang)
}

/**
 * Bids newest first, each under the label the API gives its buyer: "Bidder 1"
 * for whoever bid first, "You" for the viewer. Buyer ids are not public; the
 * lot's operator also gets the id, shown after the label.
 * Heading-free, so the caller can title it or let a Sheet header do that.
 */
export function BidHistory({ bids, lang = 'en' }: { bids: Bid[]; lang?: Lang }) {
  const T = SHARED[lang].bids
  const { dateTime, rupiahPerKg } = FORMATS[lang]
  const ordered = [...bids].sort((a, b) => b.created_at.localeCompare(a.created_at))

  return (
    <>
      {ordered.length === 0 ? (
        <p className="text-body-sm text-ink-muted">{T.empty}</p>
      ) : (
        <ol className="flex flex-col divide-y divide-line">
          {ordered.map((bid, index) => (
            <li key={bid.id} className="flex items-baseline justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="text-num-sm tabular-nums text-ink">
                  {rupiahPerKg(Number(bid.amount_per_kg))}
                  {index === 0 && <span className="text-body-sm ml-2 text-ink-muted">{T.highest}</span>}
                </p>
                <p className={['truncate text-body-sm', bid.is_you ? 'text-ink' : 'text-ink-muted'].join(' ')}>
                  {bidderLabel(bid, lang)}
                  {bid.buyer_id && !bid.is_you && <span className="text-num-sm"> · {buyerName(bid.buyer_id, lang)}</span>}
                </p>
              </div>
              <p className="shrink-0 text-num-sm tabular-nums text-ink-muted">
                {dateTime(bid.created_at)}
              </p>
            </li>
          ))}
        </ol>
      )}
    </>
  )
}
