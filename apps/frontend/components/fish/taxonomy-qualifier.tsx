import { WarningCircle } from '@phosphor-icons/react/dist/ssr'
import type { TaxonomyStatus } from '@/lib/api/fish'
import { SHARED, type Lang } from '@/lib/strings/shared'

// Anything other than VERIFIED_TAXONOMY must stay visible beside the name.
export interface TaxonomyQualifierProps {
  status: TaxonomyStatus
  label: string
  lang?: Lang
}

const COPY = {
  TAXONOMY_REVIEW_REQUIRED: 'reviewRequired',
  MEDIUM_CONFIDENCE_LABEL_AMBIGUITY: 'ambiguous',
  MIXED_TAXONOMY: 'mixed',
} as const satisfies Record<Exclude<TaxonomyStatus, 'VERIFIED_TAXONOMY'>, string>

export function TaxonomyQualifier({ status, label, lang = 'en' }: TaxonomyQualifierProps) {
  if (status === 'VERIFIED_TAXONOMY') return null

  const T = SHARED[lang].taxonomy
  const message = status === 'MIXED_TAXONOMY' && label === 'tuna' ? T.mixedTuna : T[COPY[status]]

  return (
    <p className="text-body-sm flex items-start gap-1.5 text-state-warn">
      <WarningCircle className="mt-0.5 size-4 shrink-0" weight="fill" aria-hidden />
      <span>{message}</span>
    </p>
  )
}
