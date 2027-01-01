import Link from 'next/link'
import { notFound } from 'next/navigation'
import { Button } from '@/components/common/button'
import { KnowledgeCardView } from '@/components/fish/knowledge-card'
import { ReviewsRatings } from '@/components/fish/reviews-ratings'
import { SpeciesArt } from '@/components/fish/species-art'
import { SpeciesHeader } from '@/components/fish/species-header'
import { getDiscover, getLot, listReviews, lotPhotoUrl, type Review } from '@/lib/api/commerce'
import { getMeAsServer } from '@/lib/api/server'
import { BUYER } from '@/lib/buyer/strings'

const T = BUYER.discover

export const dynamic = 'force-dynamic'

/**
 * Where a diner lands after scanning the Pelagis QR a restaurant printed.
 *
 * The same fish page a buyer sees, inside the same app shell, minus bidding:
 * the knowledge card, protein, and other buyers' ratings. Bidding needs a buyer
 * account, so a signed-out visitor is offered sign-in instead. The URL is the
 * one printed on the card, so it must keep working for as long as cards exist.
 */
export default async function DiscoverPage({
  params,
}: {
  params: Promise<{ slug: string }>
}) {
  const { slug } = await params
  let data
  try {
    data = await getDiscover(slug)
  } catch {
    notFound()
  }
  const label = data.species_id.replace('species_', '')

  let reviews: Review[] = []
  try {
    reviews = await listReviews(data.lot_id)
  } catch {
    // The fish page stands without its ratings.
  }

  // Only for the catch photo; the page does not depend on it.
  let photoUrl: string | undefined
  try {
    photoUrl = lotPhotoUrl(await getLot(data.lot_id))
  } catch {
    photoUrl = undefined
  }

  let signedIn = false
  try {
    await getMeAsServer()
    signedIn = true
  } catch {
    // A diner, most likely.
  }

  return (
    <div lang="id" data-page="discover" className="mx-auto flex max-w-[720px] flex-col gap-6 pb-8">
      <SpeciesHeader label={label} scientificName={data.card.scientific_name} verified lang="id" />
      {photoUrl ? (
        // eslint-disable-next-line @next/next/no-img-element -- served by the API, another origin
        <img src={photoUrl} alt={BUYER.common.catchPhoto} className="aspect-[4/3] w-full rounded-[var(--radius-card)] object-cover" />
      ) : (
        <SpeciesArt label={label} className="aspect-[4/3] w-full rounded-[var(--radius-card)]" lang="id" />
      )}
      <KnowledgeCardView card={data.card} label={label} lang="id" />
      <ReviewsRatings reviews={reviews} lang="id" />
      <section className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-line px-5 py-5">
        <h2 className="text-h3 text-ink">{T.title}</h2>
        <p className="text-body-sm text-ink-muted">
          {T.body}
          {!signedIn && ` ${T.bodySignIn}`}
        </p>
        <div className="flex flex-wrap gap-2">
          <Link href={`/marketplace/${encodeURIComponent(data.lot_id)}`}>
            <Button type="button">{T.viewLot}</Button>
          </Link>
          <Link href="/marketplace">
            <Button type="button" variant="secondary">
              {T.allLots}
            </Button>
          </Link>
          {!signedIn && (
            <Link href={`/account?next=${encodeURIComponent(`/marketplace/${data.lot_id}`)}`}>
              <Button type="button" variant="secondary">
                {T.signInToBid}
              </Button>
            </Link>
          )}
        </div>
      </section>
    </div>
  )
}
