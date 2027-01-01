// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ placeBid: vi.fn(), getLot: vi.fn(), listBids: vi.fn() }))
vi.mock('@/lib/api/commerce', async (original) => ({ ...(await original<object>()), ...api }))

import { LotDetail } from './lot-detail'
import type { Lot } from '@/lib/api/commerce'

beforeAll(() => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})
afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

const lot = {
  id: 'l1', species_id: 'species_tenggiri', status: 'active', quantity_kg: '25', starting_price_per_kg: '60000.00',
  current_highest_per_kg: '68000.00', auction_ends_at: new Date(Date.now() + 3_600_000).toISOString(),
  public_slug: 's', batch_index: 1, batch_size: 1, won_by_you: false,
} as unknown as Lot

it('accepts any bid above the highest, as the API does, and refuses an equal one', async () => {
  api.getLot.mockResolvedValue(lot)
  api.listBids.mockResolvedValue([])
  api.placeBid.mockResolvedValue({ id: 'b', amount_per_kg: '68100', created_at: '2026-12-19T00:00:00Z', bidder: 'You', is_you: true })
  render(<LotDetail lot={lot} card={null} reasons={[]} reviews={[]} viewer="buyer" />)
  fireEvent.click(screen.getAllByRole('button', { name: 'Pasang bid' })[0])
  const sheet = within(await screen.findByRole('dialog', { name: 'Pasang bid' }))
  const price = sheet.getByLabelText('Harga per kg') as HTMLInputElement
  expect(price.value).toBe('69000')

  fireEvent.change(price, { target: { value: '68000' } })
  fireEvent.click(sheet.getByRole('button', { name: 'Pasang bid' }))
  expect(sheet.getByText(/Harga terlalu rendah\. Bid harus lebih tinggi dari/)).toBeTruthy()
  expect(api.placeBid).not.toHaveBeenCalled()

  fireEvent.change(price, { target: { value: '68100' } })
  fireEvent.click(sheet.getByRole('button', { name: 'Pasang bid' }))
  await waitFor(() => expect(api.placeBid).toHaveBeenCalledWith('l1', '68100'))
})
