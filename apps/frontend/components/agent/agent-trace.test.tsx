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
