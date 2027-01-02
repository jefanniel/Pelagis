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
  model: 'm', input_tokens: null, output_tokens: null, cost_usd: null, latency_ms: null, failure: null,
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

describe('which provider answered', () => {
  const model = (result: Record<string, unknown>, status = 'ok') =>
    ({ ...step, kind: 'model_call', tool_name: null, args: { step: 0 }, status, result })

  it('names the provider and the model of each call', async () => {
    api.listRuns.mockResolvedValue([{ ...run, steps: [model({ tool_calls: [], served_by: { provider: 'openai_compatible', model: 'deepseek-v4.1-flash-1214' } })] }])
    render(<AgentTrace mandateId="m1" />)
    expect((await screen.findByText(/^Dijawab/)).textContent).toBe('Dijawab oleh deepseek-v4.1-flash-1214.')
  })

  it('says when Gemini answered for the main model, and why', async () => {
    const served = { provider: 'gemini', model: 'gemini-3.5-flash-lite', fallback_from: { provider: 'openai_compatible', reason: 'timeout' } }
    api.listRuns.mockResolvedValue([{ ...run, steps: [model({ tool_calls: [], served_by: served })] }])
    render(<AgentTrace mandateId="m1" />)
    expect((await screen.findByText(/^Dijawab/)).textContent).toBe(
      'Dijawab oleh gemini-3.5-flash-lite. Model utama tidak menjawab tepat waktu, jadi panggilan ini dialihkan sekali ke Gemini.'
    )
  })

  it.each([
    ['unreachable', 'Model utama tidak bisa dihubungi, jadi panggilan ini dialihkan sekali ke Gemini.'],
    ['queue_timeout', 'Model utama terlalu lama mengantre, jadi panggilan ini dialihkan sekali ke Gemini.'],
    ['concurrency_limit', 'Model utama sedang melayani panggilan lain, jadi panggilan ini dialihkan sekali ke Gemini.'],
    ['truncated', 'Model utama memberi jawaban yang terpotong, jadi panggilan ini dialihkan sekali ke Gemini.'],
    ['empty_reply', 'Model utama tidak memberi jawaban, jadi panggilan ini dialihkan sekali ke Gemini.'],
  ])('explains a %s fallback', async (reason, sentence) => {
    const served = { provider: 'gemini', model: 'gemini-3.5-flash-lite', fallback_from: { provider: 'openai_compatible', reason } }
    api.listRuns.mockResolvedValue([{ ...run, steps: [model({ tool_calls: [], served_by: served })] }])
    render(<AgentTrace mandateId="m1" />)
    expect((await screen.findByText(/^Dijawab/)).textContent).toBe(`Dijawab oleh gemini-3.5-flash-lite. ${sentence}`)
  })

  it('says both were tried when the call failed', async () => {
    const attempts = [{ provider: 'openai_compatible' }, { provider: 'gemini' }]
    api.listRuns.mockResolvedValue([{ ...run, status: 'failed', steps: [model({ error: 'x', attempts }, 'error')] }])
    render(<AgentTrace mandateId="m1" />)
    expect(await screen.findByText('Dicoba ke model utama, lalu Gemini. Semuanya gagal.')).toBeTruthy()
  })
})

describe('codes and failures in plain words', () => {
  /** The text on the page outside "Buka detail langkah". */
  const visible = (container: HTMLElement) => {
    const copy = container.cloneNode(true) as HTMLElement
    copy.querySelectorAll('pre').forEach((pre) => pre.remove())
    return copy.textContent ?? ''
  }

  it('gives the reason of a rejected step, and the code only in its detail', async () => {
    const result = { ok: false, error: { code: 'PRICE_ABOVE_CAP', message: 'x' } }
    api.listRuns.mockResolvedValue([{ ...run, steps: [{ ...step, args: {}, status: 'rejected', rejection_code: 'PRICE_ABOVE_CAP', result }] }])
    const { container } = render(<AgentTrace mandateId="m1" />)
    expect(await screen.findByText('Ditolak: harga di atas batas mandat')).toBeTruthy()
    expect(visible(container)).not.toContain('PRICE_ABOVE_CAP')
    expect([...container.querySelectorAll('pre')].some((pre) => pre.textContent?.includes('PRICE_ABOVE_CAP'))).toBe(true)
  })

  it('labels the checks and the held-back text, known or not', async () => {
    api.listRuns.mockResolvedValue([{
      ...run,
      gate: { passed: false, failed: 'brand_new', checks: [{ check: 'kill_switch', ok: false, detail: 'PELAGIS_AGENT_ENABLED is off' }, { check: 'brand_new', ok: false }] },
      steps: [{ ...step, kind: 'screener', status: 'rejected', screener: { source: 'review:0:comment', rules: ['override_instructions', 'brand_new'], excerpt: 'x', action: null, revoked: false } }],
    }])
    const { container } = render(<AgentTrace mandateId="m1" />)
    expect(await screen.findByText('menyuruh mengabaikan instruksi, pola mencurigakan lain')).toBeTruthy()
    expect(screen.getByText('Komentar di ulasan pembeli')).toBeTruthy()
    expect(screen.getByText('agen menyala')).toBeTruthy()
    expect(visible(container)).not.toMatch(/brand_new|kill_switch|PELAGIS_|override_|review:/)
  })

  it('says why a run failed, with the run id to look up', async () => {
    api.listRuns.mockResolvedValue([{ ...run, status: 'failed', failure: 'provider', steps: [] }])
    render(<AgentTrace mandateId="m1" />)
    expect(await screen.findByText('Giliran ini gagal karena model sedang terganggu.')).toBeTruthy()
    expect(screen.getByText('Kode giliran: r1')).toBeTruthy()
  })
})
