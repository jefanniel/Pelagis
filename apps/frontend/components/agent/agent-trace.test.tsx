// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ listRuns: vi.fn() }))
vi.mock('@/lib/api/agent', () => api)

import { AgentTrace } from './agent-trace'

afterEach(cleanup)

const step = {
  index: 0, kind: 'tool_call', tool_name: 'get_lots', status: 'ok', rejection_code: null, latency_ms: 12,
  at: '2026-12-20T03:00:00Z', screener: null, result: null,
  args: { lot_ids: ['demo_agent_live_1', 'demo_agent_live_2'], filter: { size: 'L' }, limit: 5 },
}
const run = {
  id: 'r1', status: 'completed', terminal_action: 'done', event: null, gate: { passed: true, checks: [] },
  model: 'm', input_tokens: null, output_tokens: null, cost_usd: null, latency_ms: null, error: null,
  started_at: '2026-12-20T03:00:00Z', steps: [step],
}

describe('tool arguments', () => {
  it('can wrap between JSON items, and never in the middle of a word', async () => {
    api.listRuns.mockResolvedValue([run])
    const { container } = render(<AgentTrace mandateId="m1" />)
    const summary = await screen.findByText(/lot_ids=/)
    expect(summary.textContent).toBe(
      'lot_ids=[ "demo_agent_live_1", "demo_agent_live_2" ] · filter={ "size": "L" } · limit=5'
    )
    // A long id may move to the next line whole, away from its key.
    expect(summary.querySelectorAll('wbr')).toHaveLength(3)
    expect(summary.className).not.toContain('break-all')
    const block = container.querySelector('pre')!
    expect(block.className).toContain('overflow-auto')
    expect(block.className).not.toMatch(/break-(words|all)/)
  })
})

describe('lots by name', () => {
  const lots = { demo_agent_lot_live_1: { species_id: 'species_tenggiri', quantity_kg: '20.000', landing_point: 'PPI Muara Angke' } }

  it('names the lot in the trigger and the arguments, and keeps the raw id in the detail', async () => {
    api.listRuns.mockResolvedValue([{
      ...run,
      lots,
      event: { type: 'outbid', payload: { lot_id: 'demo_agent_lot_live_1' }, at: null },
      steps: [{ ...step, tool_name: 'get_lot', args: { lot_id: 'demo_agent_lot_live_1' } }],
    }])
    const { container } = render(<AgentTrace mandateId="m1" />)
    expect(await screen.findByText('Bid Anda disalip: lot 20 kg tenggiri, PPI Muara Angke')).toBeTruthy()
    // kg() joins number and unit with a no-break space.
    expect(screen.getByText(/^lot=/).textContent?.replace(/\s/g, ' ')).toBe('lot=20 kg tenggiri, PPI Muara Angke')
    expect(container.querySelector('pre')!.textContent).toContain('demo_agent_lot_live_1')
  })

  it('falls back to the id for a lot the API could not name', async () => {
    api.listRuns.mockResolvedValue([{ ...run, lots: {}, steps: [{ ...step, tool_name: 'get_lot', args: { lot_id: 'x9' } }] }])
    render(<AgentTrace mandateId="m1" />)
    expect((await screen.findByText(/^lot_id=/)).textContent).toBe('lot_id=x9')
  })
})
