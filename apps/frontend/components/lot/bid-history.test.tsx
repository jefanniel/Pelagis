// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import type { Bid } from '@/lib/api/commerce'
import { BidHistory } from './bid-history'

afterEach(cleanup)

const bid = (buyer_id: string, n: number) =>
  ({ id: `b${n}`, lot_id: 'l', buyer_id, bidder: `Bidder ${n}`, is_you: false, amount_per_kg: `${60000 + n}`,
     created_at: `2026-12-20T03:0${n}:00Z` }) as unknown as Bid

it('names the demo bots for the operator instead of showing their ids', () => {
  render(<BidHistory lang="id" bids={[bid('buyer_bot_1', 1), bid('buyer_bot_demo', 2), bid('buyer_dewi', 3)]} />)
  expect(screen.getByText(/^Penawar 1/).textContent).toBe('Penawar 1 · Bot demo 1')
  expect(screen.getByText(/^Penawar 2/).textContent).toBe('Penawar 2 · Bot demo')
  expect(screen.getByText(/^Penawar 3/).textContent).toBe('Penawar 3 · buyer_dewi')
})
