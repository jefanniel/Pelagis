import type { ComponentType } from 'react'
import {
  ArrowsClockwise,
  Barbell,
  CookingPot,
  ForkKnife,
  Info,
  ShieldCheck,
  ShoppingCart,
  Waves,
} from '@phosphor-icons/react/dist/ssr'
import type { IconProps } from '@phosphor-icons/react'
import { isUnresolved } from '@/lib/species'
import { TaxonomyQualifier } from '@/components/fish/taxonomy-qualifier'
import { SourceList } from '@/components/fish/source-list'
import type { KnowledgeCard } from '@/lib/api/fish'
import { normaliseDashes } from '@/lib/format'
import { formatProtein, proteinFor } from '@/lib/nutrition'
import { SHARED, type Lang } from '@/lib/strings/shared'

// The verified surface. ReviewsRatings stays a sibling, never a child.
export interface KnowledgeCardViewProps {
  card: KnowledgeCard
  /** Normalized CV label, so MIXED_TAXONOMY on tuna can name the genus. */
  label: string
  /** Headings and labels. The card itself is generated in Indonesian either way. */
  lang?: Lang
}

// Cards built wholly from the reference notes carry this limitation (in
// Indonesian, or in English on older snapshots): the demo seed's, and a lot
// published while card generation was unavailable. SAMPLE_CARD_LIMITATION in
// apps/main_api/services/reference_cards.py.
const SAMPLE_CARD = /sample data|data contoh|fixture/i
// A published card whose empty fields were filled from Pelagis's reference
// notes says so; apps/main_api/services/reference_cards.py.
const REFERENCE_NOTES = /catatan rujukan|reference notes/i

type Provenance = 'verified' | 'sample' | 'reference' | 'unavailable'

/**
 * Only a card that cites sources has earned the verified header. A seeded
 * sample card and an identity-only card (generation was down at publication)
 * both have none, and saying "verified" over them would be false.
 */
export function cardProvenance(card: KnowledgeCard): Provenance {
  if (card.sources.length > 0) return 'verified'
  if (card.limitations.some((item) => SAMPLE_CARD.test(item))) return 'sample'
  if (card.limitations.some((item) => REFERENCE_NOTES.test(item))) return 'reference'
  return 'unavailable'
}

/**
 * The fish at a glance, one labelled row per fact, as in the Fish Knowledge
 * Card the team uses for buyers. Every row but protein comes from the
 * generated, source-cited card; protein comes from a food-composition table and
 * names that table under its value.
 */
export function KnowledgeCardView({ card, label, lang = 'en' }: KnowledgeCardViewProps) {
  const T = SHARED[lang].card
  // Card text is Indonesian, so only an English page has to mark it.
  const textLang = lang === 'en' ? 'id' : undefined
  const protein = proteinFor(label)
  const unresolved = isUnresolved(label)
  const provenance = cardProvenance(card)
  const HeaderIcon = provenance === 'verified' ? ShieldCheck : Info

  return (
    <article className="rounded-[var(--radius-card)] bg-surface px-5 py-5">
      <header
        className={[
          'text-body-sm mb-4 inline-flex items-center gap-1.5',
          provenance === 'verified' ? 'text-verified' : 'text-ink-muted',
        ].join(' ')}
      >
        <HeaderIcon className="size-4" weight={provenance === 'verified' ? 'fill' : 'regular'} aria-hidden />
        {T[provenance]}
      </header>

      <div className="flex flex-col gap-5">
        {unresolved ? (
          <p className="text-body text-ink-muted">{SHARED[lang].species.unresolved}</p>
        ) : (
          card.scientific_name && (
            <p className="text-body max-w-[65ch] text-ink-muted italic">
              {display(card.scientific_name)}
            </p>
          )
        )}

        <TaxonomyQualifier status={card.taxonomy_status} label={label} lang={lang} />

        <dl className="flex flex-col gap-2">
          <FactRow icon={ForkKnife} label={T.taste} value={card.taste} empty={T.noEvidence} lang={textLang} />
          <FactRow icon={Waves} label={T.texture} value={card.texture} empty={T.noEvidence} lang={textLang} />
          <FactRow icon={CookingPot} label={T.suitableFor} value={joined(card.processing_methods)} empty={T.noEvidence} lang={textLang} />
          <FactRow icon={ArrowsClockwise} label={T.substitutes} value={joined(card.similar_or_substitute_species)} empty={T.noEvidence} lang={textLang} />
          <FactRow icon={ShoppingCart} label={T.buyers} value={joined(card.potential_buyer_segments)} empty={T.noEvidence} lang={textLang} />
          <FactRow
            icon={Barbell}
            label={T.protein}
            value={protein ? formatProtein(protein, lang) : null}
            empty={T.noProtein}
            note={
              protein && (
                <>
                  <a href={protein.url} className="underline underline-offset-2" target="_blank" rel="noreferrer">
                    {protein.source}
                  </a>
                  , {protein.item}
                  {protein.match === 'genus' && T.sameGenus}
                </>
              )
            }
          />
        </dl>

        {card.physical_characteristics && (
          <Field heading={T.physicalTraits} body={card.physical_characteristics} lang={textLang} />
        )}
        <ChipList heading={T.commercialUses} items={card.commercial_uses} lang={textLang} />

        {card.limitations.length > 0 && (
          <section aria-labelledby="knowledge-limitations">
            <h3 id="knowledge-limitations" className="text-label mb-2 text-ink">
              {T.limitations}
            </h3>
            <ul lang={textLang} className="text-body-sm flex flex-col gap-2 text-ink-muted">
              {card.limitations.map((item) => (
                <li key={item}>{display(item)}</li>
              ))}
              {/* The stored card knows nothing about protein, which this page adds with its own source. */}
              {provenance === 'sample' && protein && <li lang={lang}>{T.onlyProtein}</li>}
            </ul>
          </section>
        )}

        {card.sources.length > 0 && (
          <section aria-labelledby="knowledge-sources">
            <h3 id="knowledge-sources" className="text-label mb-2 text-ink">
              {T.sources}
            </h3>
            <SourceList sources={card.sources} lang={lang} />
          </section>
        )}
      </div>
    </article>
  )
}

function FactRow({
  icon: Icon,
  label,
  value,
  empty,
  note,
  lang,
}: {
  icon: ComponentType<IconProps>
  label: string
  value: string | null
  empty: string
  note?: React.ReactNode
  /** Language of the value, where it differs from the page. */
  lang?: string
}) {
  return (
    <div className="flex items-start gap-3 rounded-[var(--radius-input)] border border-line px-3 py-2.5">
      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-bg-sunken text-ink" aria-hidden>
        <Icon size={18} />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5 sm:flex-row sm:items-baseline sm:gap-4">
        <dt className="text-label shrink-0 text-ink sm:w-36">{label}</dt>
        <dd className="min-w-0 flex-1">
          <p lang={value ? lang : undefined} className={value ? 'text-body text-ink' : 'text-body-sm text-ink-muted'}>
            {value ? display(value) : empty}
          </p>
          {note && <p className="text-body-sm mt-0.5 text-ink-muted">{note}</p>}
        </dd>
      </div>
    </div>
  )
}

function Field({ heading, body, lang }: { heading: string; body: string; lang?: string }) {
  return (
    <section>
      <h3 className="text-label mb-1 text-ink">{heading}</h3>
      <p lang={lang} className="text-body max-w-[65ch] text-ink-muted">{display(body)}</p>
    </section>
  )
}

function ChipList({ heading, items, lang }: { heading: string; items: string[]; lang?: string }) {
  if (items.length === 0) return null
  return (
    <section>
      <h3 className="text-label mb-2 text-ink">{heading}</h3>
      <ul lang={lang} className="text-body-sm flex flex-col gap-1 text-ink-muted">
        {items.map((item) => (
          <li key={item}>{display(item)}</li>
        ))}
      </ul>
    </section>
  )
}

function joined(items: string[]): string | null {
  return items.length ? items.join(', ') : null
}

/** Strips long dashes and leaked markdown headings from generated text. */
function display(text: string): string {
  return normaliseDashes(text.replace(/^#{1,6}\s+/gm, ''))
}
