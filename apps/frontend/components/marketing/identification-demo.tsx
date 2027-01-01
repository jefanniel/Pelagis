'use client'

import { useState } from 'react'
import { PredictionCard } from '@/components/fish/prediction-card'
import { SpeciesArt } from '@/components/fish/species-art'
import type { IdentificationResult } from '@/lib/api/fish'
import { LANDING } from '@/lib/marketing/strings'
import { speciesNameIn } from '@/lib/species'

// A client leaf so the landing page stays a Server Component. It is also the
// real component with real state, not a screenshot of one.
export function IdentificationDemo({ result }: { result: IdentificationResult }) {
  const [confirmed, setConfirmed] = useState<string | null>(null)

  return (
    <div className="flex flex-col gap-5">
      {/* The catch the model is reading. Without it the section argues about a
          judgement call with nothing on the table to judge. */}
      <SpeciesArt
        label={result.prediction.normalized_label}
        className="aspect-[16/10] w-full rounded-[var(--radius-card)]"
        sizes="(max-width: 1024px) 100vw, 50vw"
        lang="id"
      />
      <PredictionCard result={result} onConfirm={setConfirmed} lang="id" />
      {confirmed && (
        <p className="text-body-sm text-ink-muted" aria-live="polite">
          {LANDING.identify.confirmed(speciesNameIn('id', labelFor(result, confirmed)))}
        </p>
      )}
    </div>
  )
}

function labelFor(result: IdentificationResult, speciesId: string): string {
  const match = result.top_candidates.find((c) => c.species_id === speciesId)
  return match?.normalized_label ?? result.prediction.normalized_label
}
