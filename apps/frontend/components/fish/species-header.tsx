import { ShieldCheck } from '@phosphor-icons/react/dist/ssr'
import { isUnresolved, resolveSpecies, speciesNameIn } from '@/lib/species'
import { SHARED, type Lang } from '@/lib/strings/shared'

// Unknown labels render as-is, so a model update cannot white-screen the operator.
export interface SpeciesHeaderProps {
  label: string
  /** Overrides the map when the card already carries a scientific name. */
  scientificName?: string | null
  /** An operator confirmed or corrected the species of this catch. It says nothing about the card. */
  verified?: boolean
  lang?: Lang
}

export function SpeciesHeader({
  label,
  scientificName,
  verified = false,
  lang = 'en',
}: SpeciesHeaderProps) {
  const resolved = resolveSpecies(label)
  const unresolved = isUnresolved(label)
  const known = scientificName === undefined ? resolved.scientificName : scientificName
  const sci = unresolved ? null : known
  // The other name: the market name on an English page, the English one (which
  // the knowledge card uses) on an Indonesian page.
  const name = speciesNameIn(lang, label)
  const other = lang === 'id' ? resolved.commonName : resolved.localName
  const second = other !== name ? other : null

  return (
    <header className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-h1 text-ink">{name}</h2>
        {verified && !unresolved && (
          <span className="text-body-sm inline-flex items-center gap-1.5 text-verified">
            <ShieldCheck className="size-4" weight="fill" aria-hidden />
            {SHARED[lang].species.verified}
          </span>
        )}
      </div>
      {unresolved && <p className="text-body text-ink-muted">{SHARED[lang].species.unresolved}</p>}
      {(second || sci) && (
        <p className="text-body max-w-[65ch] text-ink-muted">
          {second && <span lang={lang === 'id' ? 'en' : 'id'}>{second}</span>}
          {second && sci && ' · '}
          {sci && <span className="italic">{sci}</span>}
        </p>
      )}
    </header>
  )
}
