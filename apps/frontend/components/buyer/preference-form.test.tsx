// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  savePreferences: vi.fn(),
  previewPreferences: vi.fn(),
  getRecommendations: vi.fn(),
  matchedLotIds: vi.fn(() => []),
}))
vi.mock('@/lib/api/preferences', () => api)

import { PreferenceForm } from './preference-form'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('PreferenceForm in Indonesian', () => {
  it('shows Indonesian labels and saves the same English values as before', async () => {
    api.previewPreferences.mockResolvedValue(null)
    api.savePreferences.mockResolvedValue({})
    api.getRecommendations.mockResolvedValue({ items: [] })
    render(
      <PreferenceForm
        buyerId="buyer_1"
        initial={{
          buyer_id: 'buyer_1', business_type: 'restaurant', intended_uses: ['fried'], characteristics: ['white flesh'],
          max_price_per_kg: '68000.00', min_quantity_kg: null, latitude: -6.104, longitude: 106.792,
        }}
      />
    )
    expect(screen.getByRole('button', { name: 'digoreng' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: 'daging putih' }).getAttribute('aria-pressed')).toBe('true')

    fireEvent.click(screen.getByRole('button', { name: 'bakso ikan' }))
    fireEvent.click(screen.getByRole('button', { name: 'gurih' }))
    fireEvent.change(screen.getByLabelText('Jenis usaha'), { target: { value: 'seafood_retailer' } })
    fireEvent.click(screen.getByRole('button', { name: 'Simpan perubahan' }))

    await waitFor(() => expect(api.savePreferences).toHaveBeenCalled())
    expect(api.savePreferences.mock.calls[0][1]).toEqual({
      business_type: 'seafood_retailer',
      intended_uses: ['fried', 'fish balls'],
      characteristics: ['white flesh', 'savory'],
      max_price_per_kg: '68000',
      min_quantity_kg: null,
      latitude: -6.104,
      longitude: 106.792,
    })
  })
})
