// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, kindFromResponse, messageFor } from '@/lib/api/errors'
import { SPECIES } from '@/lib/species'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }) }))
vi.mock('@/lib/image', () => ({ downscaleImage: vi.fn(async (file: Blob) => file) }))
vi.mock('@/lib/api/commerce', () => ({ listLandingPoints: vi.fn().mockResolvedValue([]), publishLot: vi.fn() }))

import { publishLot } from '@/lib/api/commerce'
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
  fireEvent.click(await screen.findByRole('button', { name: 'Kenali ikan' }))
  fireEvent.click((await screen.findAllByRole('button', { name: 'Pilih jenis ikan sendiri' }))[0])
  fireEvent.click(await screen.findByRole('button', { name: SPECIES.tenggiri.localName }))
}

describe('lot weight, read like the mandate form', () => {
  async function publishWith(weight: string) {
    await pickTenggiriByHand({
      declareSpecies: vi.fn().mockResolvedValue(DECLARED),
      loadKnowledge: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')),
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Isi detail lot' }))
    fireEvent.change(await screen.findByLabelText('Berat per lot'), { target: { value: weight } })
    fireEvent.change(screen.getByLabelText('Jumlah lot'), { target: { value: '2' } })
    fireEvent.change(screen.getByLabelText('Harga awal per kg'), { target: { value: '60.000' } })
  }

  it.each([
    ['1.250', '1250', 'Total 2 lot × 1.250 kg = 2.500 kg'],
    ['1,25', '1.25', 'Total 2 lot × 1,25 kg = 2,5 kg'],
    ['12,5', '12.5', 'Total 2 lot × 12,5 kg = 25 kg'],
  ])('%s is published as %s kg', async (typed, sent, total) => {
    await publishWith(typed)
    expect(screen.getByText(total)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Publikasikan lot' }))
    await waitFor(() => expect(publishLot).toHaveBeenCalledWith(expect.objectContaining({ quantity_kg: sent, lot_count: 2 })))
  })

  it('asks again for a weight that could be read two ways', async () => {
    await publishWith('1,250')
    fireEvent.click(screen.getByRole('button', { name: 'Publikasikan lot' }))
    expect(await screen.findByText('Isi berat setiap lot dalam kg. Contoh: 12,5 atau 1.250.')).toBeTruthy()
    expect(publishLot).not.toHaveBeenCalled()
  })
})

describe('recognition queue full', () => {
  it('says it is busy and offers another try and the species list', async () => {
    const busy = new ApiError(kindFromResponse(503, 'fish identification is busy'), 503)
    const identifyCatch = vi.fn().mockResolvedValue({
      ok: false, kind: busy.kind, userMessage: busy.userMessage, retryable: busy.retryable, status: 503,
    })
    await pickTenggiriByHand({ identifyCatch, declareSpecies: vi.fn().mockResolvedValue(new Promise(() => {})) })
    expect(screen.getByText('Pengenalan ikan sedang ramai. Coba lagi sebentar.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Coba lagi' }))
    await waitFor(() => expect(identifyCatch).toHaveBeenCalledTimes(2))
  })

  it('keeps any other 503 as an outage', () => {
    expect(kindFromResponse(503, 'fish identification service is temporarily unavailable')).toBe('cv_unavailable')
  })
})

describe('a fish card that failed', () => {
  it('tells an invalid card from one that could not be made', () => {
    expect(kindFromResponse(502, 'Kartu ikan tidak lolos pemeriksaan.')).toBe('generation_invalid')
    expect(kindFromResponse(502, 'Kartu ikan belum bisa dibuat sekarang.')).toBe('generation_unavailable')
    expect(kindFromResponse(502, 'cv returned an unsupported species label')).toBe('cv_label_unsupported')
  })
})

describe('IdentifyFlow offline (finding 21)', () => {
  it('says so when naming the species by hand cannot reach the server, and keeps the list open', async () => {
    await pickTenggiriByHand({ declareSpecies: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')) })
    expect(await screen.findByText(messageFor('offline'))).toBeTruthy()
    expect(screen.getByRole('button', { name: SPECIES.tenggiri.localName })).toBeTruthy()
  })

  it('stops loading the knowledge card and offers a retry when it cannot be fetched', async () => {
    await pickTenggiriByHand({
      declareSpecies: vi.fn().mockResolvedValue(DECLARED),
      loadKnowledge: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')),
    })
    expect(await screen.findByRole('button', { name: 'Coba lagi' })).toBeTruthy()
    expect(screen.queryByText(/Preparing the knowledge card/)).toBeNull()
  })
})
