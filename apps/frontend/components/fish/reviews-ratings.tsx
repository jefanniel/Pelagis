import { ChatCircle, Star } from '@phosphor-icons/react/dist/ssr'
import { EmptyState } from '@/components/common/empty-state'
import { normaliseDashes } from '@/lib/format'
import { FORMATS } from '@/lib/format-lang'
import { SHARED, type Lang } from '@/lib/strings/shared'
import type { Review } from '@/lib/api/commerce'

// The unverified surface: what other buyers report, never styled like the
// verified knowledge card. Reviews are keyed to the species, so a rating earned
// on one lot shows on every lot of that fish.
export function ReviewsRatings({ reviews, lang = 'en' }: { reviews: Review[]; lang?: Lang }) {
  const T = SHARED[lang].reviews
  const average =
    reviews.length === 0
      ? null
      : reviews.reduce((sum, review) => sum + review.processing_suitability, 0) / reviews.length

  return (
    <section className="rounded-[var(--radius-card)] bg-bg-sunken px-5 py-5" aria-labelledby="reviews-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="reviews-heading" className="text-h3 text-ink">
          {T.title}
        </h2>
        {average !== null && (
          <p className="text-body-sm flex items-center gap-1.5 text-ink">
            <Stars value={average} lang={lang} />
            <span className="tabular-nums">{FORMATS[lang].oneDecimalPlace(average)}</span>
            <span className="text-ink-muted">· {T.count(reviews.length)}</span>
          </p>
        )}
      </div>
      <p className="text-body-sm mt-1 text-ink-muted">
        {T.intro}
      </p>
      {reviews.length === 0 ? (
        <EmptyState icon={ChatCircle} message={T.empty} />
      ) : (
        <ul className="mt-4 flex flex-col divide-y divide-line">
          {reviews.map((review) => (
            <li key={review.id} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0">
              <div className="flex items-center justify-between gap-3">
                <p className="text-label text-ink">{normaliseDashes(review.actual_use)}</p>
                <Stars value={review.processing_suitability} lang={lang} />
              </div>
              {review.demo_attack && (
                <p className="text-label w-fit rounded-full bg-state-warn/10 px-2.5 py-1 text-state-warn">{T.demoAttack}</p>
              )}
              {review.comment && (
                <p className="text-body-sm text-ink-muted">{normaliseDashes(review.comment)}</p>
              )}
              {review.substitute_acceptance === true && (
                <p className="text-body-sm text-ink-muted">{T.substitute}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** Five stars, filled to the nearest whole star, with the number for screen readers. */
export function Stars({ value, lang = 'en' }: { value: number; lang?: Lang }) {
  const filled = Math.round(value)
  return (
    <span className="flex items-center gap-0.5" role="img" aria-label={SHARED[lang].reviews.rated(FORMATS[lang].oneDecimalPlace(value))}>
      {[1, 2, 3, 4, 5].map((index) => (
        <Star
          key={index}
          size={14}
          weight={index <= filled ? 'fill' : 'regular'}
          className={index <= filled ? 'text-accent-bright' : 'text-ink-faint'}
          aria-hidden
        />
      ))}
    </span>
  )
}
