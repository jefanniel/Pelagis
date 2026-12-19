// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { messageFor } from '@/lib/api/errors'
import { SPECIES } from '@/lib/species'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }) }))
vi.mock('@/lib/image', () => ({ downscaleImage: vi.fn(async (file: Blob) => file) }))
vi.mock('@/lib/api/commerce', () => ({ listLandingPoints: vi.fn().mockResolvedValue([]), publishLot: vi.fn() }))

import { IdentifyFlow } from './identify-flow'

const CV_DOWN = { ok: false as const, kind: 'cv_unavailable' as const, userMessage: 'Identification is unavailable.',
                  retryable: true, status: 503 }
const DECLARED = { ok: true as const, data: { prediction_id: 'pred1', model_version: 'manual',
                                              verified_species_id: 'species_tenggiri', normalized_label: 'tenggiri' } }

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:catch')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

async function pickTenggiriByHand(props: Partial<React.ComponentProps<typeof IdentifyFlow>>) {
  const { container } = render(
    <IdentifyFlow identifyCatch={vi.fn().mockResolvedValue(CV_DOWN)} confirmSpecies={vi.fn()}
                  loadKnowledge={vi.fn()} declareSpecies={vi.fn()} {...props} />
  )
  const upload = container.querySelectorAll('input[type=file]')[1]
  fireEvent.change(upload, { target: { files: [new File(['x'], 'catch.jpg', { type: 'image/jpeg' })] } })
  fireEvent.click(await screen.findByRole('button', { name: 'Identify' }))
  fireEvent.click((await screen.findAllByRole('button', { name: 'Choose the species myself' }))[0])
  fireEvent.click(await screen.findByRole('button', { name: SPECIES.tenggiri.commonName }))
}

describe('IdentifyFlow offline (finding 21)', () => {
  it('says so when naming the species by hand cannot reach the server, and keeps the list open', async () => {
    await pickTenggiriByHand({ declareSpecies: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')) })
    expect(await screen.findByText(messageFor('offline'))).toBeTruthy()
    expect(screen.getByRole('button', { name: SPECIES.tenggiri.commonName })).toBeTruthy()
  })

  it('stops loading the knowledge card and offers a retry when it cannot be fetched', async () => {
    await pickTenggiriByHand({
      declareSpecies: vi.fn().mockResolvedValue(DECLARED),
      loadKnowledge: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')),
    })
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeTruthy()
    expect(screen.queryByText(/Preparing the knowledge card/)).toBeNull()
  })
})
