// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { PredictionCard } from './prediction-card'

afterEach(cleanup)

function show(top: number, others: number[] = [], lang: 'id' | 'en' = 'id') {
  const labels = ['tenggiri', 'kembung', 'tuna']
  const candidates = [top, ...others].map((confidence, i) => ({
    species_id: `species_${labels[i]}`, normalized_label: labels[i], confidence,
  }))
  render(
    <PredictionCard
      lang={lang}
      onConfirm={() => {}}
      result={{
        prediction_id: 'p', model_version: 'v1', threshold: 0.8, verification_status: 'pending',
        status: others.length ? 'low_confidence_human_verification_required' : 'confident_prediction',
        prediction: candidates[0], top_candidates: others.length ? candidates : [],
      }}
    />
  )
}

it.each([
  [1, 'di atas 99%'],
  [0.9951, 'di atas 99%'],
  [0.9901, 'di atas 99%'],
  [0.99, '99%'],
  [0.91, '91%'],
])('shows a confidence of %s as %s', (value, text) => {
  show(value)
  expect(screen.getByText(text)).toBeTruthy()
  expect(screen.queryByText('100%')).toBeNull()
})

it('never shows a candidate at 0%', () => {
  show(0.55, [0.01, 0.0004])
  expect(screen.getByText('1%')).toBeTruthy()
  expect(screen.getByText('di bawah 1%')).toBeTruthy()
  expect(screen.queryByText('0%')).toBeNull()
})

it('has the same wording in English', () => {
  show(0.998, [0.002], 'en')
  expect(screen.getAllByText('over 99%').length).toBe(2)
  expect(screen.getByText('under 1%')).toBeTruthy()
})
