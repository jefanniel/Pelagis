// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ID } from '@/lib/agent/strings'
import type { Proposal } from '@/lib/api/agent'

vi.mock('@/lib/api/agent', () => ({ approveProposal: vi.fn(), rejectProposal: vi.fn() }))

import { ProposalCard } from './proposal-card'

afterEach(cleanup)

function placed(leading: boolean): Proposal {
  return {
    id: 'p1', kind: 'bid', mandate_id: 'm1', status: 'placed', reason: 'Cocok.', failure: null,
    expires_at: null, created_at: null, decided_at: null, price_per_kg: '70000', quantity_kg: '20',
    total: '1400000', benchmark: null,
    lot: { id: 'a', species_id: 'species_tenggiri', status: 'active', landing_point: null,
           highest_per_kg: leading ? '70000' : '72000', i_am_leading: leading,
           auction_ends_at: new Date(Date.now() + 3_600_000).toISOString(), minutes_left: 60,
           published_at: new Date().toISOString(), landed_at: null },
  }
}

describe('proposals nobody acted on', () => {
  it('labels an expired proposal apart from one the buyer skipped', () => {
    const { rerender } = render(<ProposalCard proposal={{ ...placed(false), status: 'expired' }} />)
    expect(screen.getByText('Kedaluwarsa')).toBeTruthy()
    rerender(<ProposalCard proposal={{ ...placed(false), status: 'rejected_by_user' }} />)
    expect(screen.getByText('Dilewati')).toBeTruthy()
    expect(screen.queryByText('Kedaluwarsa')).toBeNull()
  })
})

describe('ProposalCard (finding 15)', () => {
  it('follows later polls of a decided proposal, so an outbid buyer is not told they lead', () => {
    const { rerender } = render(<ProposalCard proposal={placed(true)} />)
    expect(screen.getByText(new RegExp(ID.proposal.youLead))).toBeTruthy()
    rerender(<ProposalCard proposal={placed(false)} />)
    expect(screen.queryByText(new RegExp(ID.proposal.youLead))).toBeNull()
  })
})
