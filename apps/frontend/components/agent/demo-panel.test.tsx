// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/lib/api/errors'
import { ID } from '@/lib/agent/strings'

const push = vi.fn()
const api = vi.hoisted(() => ({ listProposals: vi.fn(), demoOutbid: vi.fn(), demoReset: vi.fn() }))
vi.mock('@/lib/api/agent', () => api)
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }))

import { DemoPanel } from './demo-panel'

const T = ID.demo

beforeEach(() => {
  // jsdom has no <dialog> methods; the confirmation sheet uses them.
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true
  }
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.open = false
  }
  api.listProposals.mockResolvedValue([])
  api.demoReset.mockResolvedValue({ lots: 21 })
  push.mockReset()
})
afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('demo reset (findings 1 and 16)', () => {
  it('asks first, then resets and goes back to the mandate list', async () => {
    render(<DemoPanel mandateId="m1" onChange={() => {}} botControls={false} reset />)
    fireEvent.click(screen.getByRole('button', { name: T.reset }))
    expect(api.demoReset).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByRole('button', { name: T.resetConfirm }))
    await waitFor(() => expect(api.demoReset).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/agent'))
  })

  it('says why a reset was refused and stays on the page', async () => {
    api.demoReset.mockRejectedValue(new ApiError('server', 429))
    render(<DemoPanel mandateId="m1" onChange={() => {}} botControls={false} reset />)
    fireEvent.click(screen.getByRole('button', { name: T.reset }))
    fireEvent.click(await screen.findByRole('button', { name: T.resetConfirm }))
    expect(await screen.findByText(T.resetTooSoon)).toBeTruthy()
    expect(push).not.toHaveBeenCalled()
  })

  it('has no reset button when the deployment has no demo data', () => {
    render(<DemoPanel mandateId="m1" onChange={() => {}} botControls reset={false} />)
    expect(screen.queryByRole('button', { name: T.reset })).toBeNull()
  })
})

describe('bot controls', () => {
  const proposal = {
    id: 'p1', kind: 'bid', status: 'pending', quantity_kg: '20.000',
    lot: { id: 'demo_agent_lot_live_1', species_id: 'species_tenggiri', landing_point: 'PPI Muara Angke' },
  }

  it('is titled as another buyer and names each lot by species, kg and landing point', async () => {
    api.listProposals.mockResolvedValue([proposal])
    api.demoOutbid.mockResolvedValue({ amount_per_kg: '68000' })
    render(<DemoPanel mandateId="m1" onChange={() => {}} />)
    expect(screen.getByRole('heading', { name: 'Simulasi pembeli lain' })).toBeTruthy()
    expect(await screen.findByText('20 kg tenggiri, PPI Muara Angke')).toBeTruthy()
    expect(screen.queryByText(/demo_agent_lot/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: T.beatPending }))
    expect(await screen.findByText('Bot memasang Rp68.000/kg di lot 20 kg tenggiri, PPI Muara Angke.')).toBeTruthy()
    expect(api.demoOutbid).toHaveBeenCalledWith('demo_agent_lot_live_1')
  })
})
