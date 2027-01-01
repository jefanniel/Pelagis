// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Lot } from '@/lib/api/commerce'

const api = vi.hoisted(() => ({ closeLot: vi.fn(), allocateLot: vi.fn(), listBids: vi.fn() }))
vi.mock('@/lib/api/commerce', () => api)
vi.mock('@/components/lot/lot-card', () => ({ LotCard: () => null }))

import { OperatorLots } from './operator-lots'

beforeEach(() => {
  // jsdom has no <dialog> methods; the confirmation sheet uses them.
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true
  }
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.open = false
  }
})
afterEach(cleanup)

it('"Tidak jadi" leaves the close dialog without closing the auction', async () => {
  const lot = { id: 'l1', status: 'active', starting_price_per_kg: '60000.00' } as unknown as Lot
  const { container } = render(<OperatorLots lots={[lot]} />)
  fireEvent.click(screen.getByRole('button', { name: 'Tutup lelang' }))
  const dialog = container.querySelector('dialog')!
  expect(dialog.open).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Tidak jadi' }))
  await vi.waitFor(() => expect(dialog.open).toBe(false))
  expect(api.closeLot).not.toHaveBeenCalled()
})
