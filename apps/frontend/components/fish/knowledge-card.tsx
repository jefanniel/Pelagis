import { Fragment, type ComponentType, type ReactNode } from 'react'
import {
  ArrowsClockwise,
  Barbell,
  CookingPot,
  ForkKnife,
  Info,
  ShieldCheck,
  ShoppingCart,
  Warning,
  Waves,
} from '@phosphor-icons/react/dist/ssr'
import type { IconProps } from '@phosphor-icons/react'
import { isUnresolved } from '@/lib/species'
import { TaxonomyQualifier } from '@/components/fish/taxonomy-qualifier'
import { SourceList } from '@/components/fish/source-list'
import type { KnowledgeCard, SourceMetadata } from '@/lib/api/fish'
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

type Provenance = 'perField' | 'verified' | 'sample' | 'reference' | 'unavailable'

function sourcedPerField(card: KnowledgeCard): boolean {
  return Object.keys(card.field_sources ?? {}).length > 0
}

/**
 * A card that knows the source of each field says so per field, and makes no
 * claim about the card as a whole. Otherwise only a card that cites sources has earned the verified header. A seeded
 * sample card and an identity-only card (generation was down at publication)
 * both have none, and saying "verified" over them would be false.
 */
export function cardProvenance(card: KnowledgeCard): Provenance {
  if (sourcedPerField(card)) return 'perField'
  if (card.sources.length > 0) return 'verified'
  if (card.limitations.some((item) => SAMPLE_CARD.test(item))) return 'sample'
  if (card.limitations.some((item) => REFERENCE_NOTES.test(item))) return 'reference'
  return 'unavailable'
}

type ListField = 'processing_methods' | 'commercial_uses' | 'similar_or_substitute_species' | 'potential_buyer_segments'
type CardField = ListField | 'taste' | 'texture' | 'physical_characteristics' | 'safety_warnings'

interface FieldContent {
  /** One line each. */
  sourced: string[]
  sources: SourceMetadata[]
  uncited: string[]
  /** False on a card stored before sources were kept per field: nothing to say about one field. */
  marked: boolean
}

/** What a field says, split into what a source supports and what only the reference notes say. */
function fieldContent(card: KnowledgeCard, field: CardField): FieldContent {
  const raw = card[field]
  const items = Array.isArray(raw) ? raw : raw ? [raw] : []
  const perField = sourcedPerField(card)
  if (!perField && card.sources.length > 0) return { sourced: lines(items), sources: [], uncited: [], marked: false }
  const ids = card.field_sources?.[field] ?? []
  if (ids.length === 0) return { sourced: [], sources: [], uncited: lines(items), marked: true }
  const notes = card.uncited_items?.[field] ?? []
  return {
    sourced: lines(items.filter((item) => !notes.includes(item))),
    sources: card.sources.filter((source) => ids.includes(source.source_id)),
    uncited: lines(notes),
    marked: true,
  }
}

/** Sentences get a line each; short names are read as one list. */
function lines(items: string[]): string[] {
  if (items.length === 0) return []
  return items.some((item) => item.endsWith('.')) ? items : [items.join(', ')]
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
  const shown = (field: CardField) => ({ content: fieldContent(card, field), lang, textLang })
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

        {(card.safety_warnings ?? []).length > 0 && (
          <section
            aria-labelledby="knowledge-safety"
            className="flex items-start gap-3 rounded-[var(--radius-input)] border border-state-warn px-3 py-2.5"
          >
            <Warning size={20} weight="fill" className="mt-0.5 shrink-0 text-state-warn" aria-hidden />
            <div className="min-w-0 flex-1">
              <h3 id="knowledge-safety" className="text-label mb-1 text-ink">{T.safety}</h3>
              <Content {...shown('safety_warnings')} />
            </div>
          </section>
        )}

        <dl className="flex flex-col gap-2">
          <FactRow icon={ForkKnife} label={T.taste}><Content {...shown('taste')} /></FactRow>
          <FactRow icon={Waves} label={T.texture}><Content {...shown('texture')} /></FactRow>
          <FactRow icon={CookingPot} label={T.suitableFor}><Content {...shown('processing_methods')} /></FactRow>
          <FactRow icon={ArrowsClockwise} label={T.substitutes}><Content {...shown('similar_or_substitute_species')} /></FactRow>
          <FactRow icon={ShoppingCart} label={T.buyers}><Content {...shown('potential_buyer_segments')} /></FactRow>
          <FactRow icon={Barbell} label={T.protein}>
            <p className={protein ? 'text-body text-ink' : 'text-body-sm text-ink-muted'}>
              {protein ? formatProtein(protein, lang) : T.noProtein}
            </p>
            {protein && (
              <p className="text-body-sm mt-0.5 text-ink-muted">
                <a href={protein.url} className="underline underline-offset-2" target="_blank" rel="noreferrer">
                  {protein.source}
                </a>
                , {protein.item}
                {protein.match === 'genus' && T.sameGenus}
              </p>
            )}
          </FactRow>
        </dl>

        {card.physical_characteristics && (
          <Section heading={T.physicalTraits}><Content {...shown('physical_characteristics')} /></Section>
        )}
        {card.commercial_uses.length > 0 && (
          <Section heading={T.commercialUses}><Content {...shown('commercial_uses')} /></Section>
        )}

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

        {/* A card marked per field links each source where it is used. */}
        {provenance === 'verified' && (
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

function FactRow({ icon: Icon, label, children }: { icon: ComponentType<IconProps>; label: string; children: ReactNode }) {
  return (
    <div className="flex items-start gap-3 rounded-[var(--radius-input)] border border-line px-3 py-2.5">
      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-bg-sunken text-ink" aria-hidden>
        <Icon size={18} />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5 sm:flex-row sm:items-baseline sm:gap-4">
        <dt className="text-label shrink-0 text-ink sm:w-36">{label}</dt>
        <dd className="min-w-0 flex-1">{children}</dd>
      </div>
    </div>
  )
}

function Section({ heading, children }: { heading: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="text-label mb-1 text-ink">{heading}</h3>
      <div className="max-w-[65ch]">{children}</div>
    </section>
  )
}

/** A field's text, with its source links or the note that it has none. */
function Content({ content, lang, textLang }: { content: FieldContent; lang: Lang; textLang?: string }) {
  const T = SHARED[lang].card
  const { sourced, sources, uncited, marked } = content
  if (sourced.length + uncited.length === 0) return <p className="text-body-sm text-ink-muted">{T.noEvidence}</p>
  return (
    <div className="flex flex-col gap-2">
      {sourced.length > 0 && (
        <div>
          <Lines items={sourced} lang={textLang} />
          {sources.length > 0 && (
            <p className="text-body-sm mt-0.5 text-ink-muted">
              {T.source}:{' '}
              {sources.map((source, i) => (
                <Fragment key={source.source_id}>
                  {i > 0 && ', '}
                  <a href={source.url} title={source.title} className="underline underline-offset-2" target="_blank" rel="noreferrer">
                    {sourceName(source, sources)}
                  </a>
                </Fragment>
              ))}
            </p>
          )}
        </div>
      )}
      {uncited.length > 0 && (
        <div>
          <Lines items={uncited} lang={textLang} />
          {marked && <p className="text-body-sm mt-0.5 text-ink-muted">{T.uncited}</p>}
        </div>
      )}
    </div>
  )
}

function Lines({ items, lang }: { items: string[]; lang?: string }) {
  return items.map((item) => (
    <p key={item} lang={lang} className="text-body text-ink">{display(item)}</p>
  ))
}

/** The publisher, or the page title where one field cites the same publisher twice. */
function sourceName(source: SourceMetadata, all: SourceMetadata[]): string {
  const repeated = all.filter((other) => other.publisher === source.publisher).length > 1
  return normaliseDashes(repeated || !source.publisher ? source.title : source.publisher)
}

/** Strips long dashes and leaked markdown headings from generated text. */
function display(text: string): string {
  return normaliseDashes(text.replace(/^#{1,6}\s+/gm, ''))
}
