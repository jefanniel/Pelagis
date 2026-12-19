// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Proposal } from '@/lib/api/agent'

const api = vi.hoisted(() => ({ listProposals: vi.fn(), approveBatch: vi.fn(), approveProposal: vi.fn(), rejectProposal: vi.fn() }))
vi.mock('@/lib/api/agent', () => api)

import { ApprovalQueue } from './approval-queue'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function pending(i: number): Proposal {
  return {
    id: `p${i}`, kind: 'bid', mandate_id: 'm1', status: 'pending', reason: 'Cocok.', failure: null,
    expires_at: null, created_at: null, decided_at: null, price_per_kg: '70000', quantity_kg: '10',
    total: '700000', benchmark: null, lot: null,
  }
}

describe('ApprovalQueue (finding 20)', () => {
  it('approves more than 20 bids in groups the API accepts', async () => {
    const all = Array.from({ length: 21 }, (_, i) => pending(i))
    api.listProposals.mockResolvedValue(all)
    api.approveBatch.mockImplementation(async (ids: string[]) => ({
      results: ids.map((id) => ({ proposal_id: id, result: 'placed', failure_code: null, message: null,
                                  proposal: { ...pending(Number(id.slice(1))), status: 'placed' } })),
      placed: ids.length, failed: 0,
    }))
    render(<ApprovalQueue />)
    fireEvent.click(await screen.findByRole('button', { name: /21/ }))
    await waitFor(() => expect(api.approveBatch).toHaveBeenCalledTimes(2))
    expect(api.approveBatch.mock.calls.map(([ids]) => ids.length)).toEqual([20, 1])
    expect(await screen.findByText(/21/, { selector: '[aria-live] p' })).toBeTruthy()
  })
})
