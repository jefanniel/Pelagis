// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Mandate } from '@/lib/api/agent'

const api = vi.hoisted(() => ({ listMandates: vi.fn() }))
vi.mock('@/lib/api/agent', () => api)

import { MandateHome } from './mandate-home'
import { MandateList } from './mandate-list'

afterEach(cleanup)

function mandate(id: string, status: Mandate['status'], over: Partial<Mandate> = {}): Mandate {
  return {
    id, status, species_id: 'species_tenggiri', target_kg: '40', max_price_per_kg: '80000', budget_total: '1000000',
    deadline: '2027-01-03T10:00:00Z', pending_proposals: 0,
    progress: { kg_won: '10', kg_leading: '20', kg_pending: '5', remaining_kg: '5' }, ...over,
  } as Mandate
}

const ALL = [
  mandate('a', 'active', { pending_proposals: 2 }),
  mandate('b', 'paused'),
  mandate('c', 'completed'),
  mandate('d', 'expired'),
  mandate('e', 'cancelled'),
  mandate('f', 'draft'),
]

const ids = () =>
  screen.getAllByRole('link', { name: /^Lihat detail/ }).map((a) => a.getAttribute('href')!.split('/').pop())

describe('mandate filters', () => {
  it.each([
    [undefined, ['a', 'b', 'c', 'd', 'e', 'f']],
    ['aktif', ['a']],
    ['dijeda', ['b']],
    ['selesai', ['c', 'd']],
    ['dibatalkan', ['e']],
    ['unknown', ['a', 'b', 'c', 'd', 'e', 'f']],
  ])('status=%s', async (filter, expected) => {
    api.listMandates.mockResolvedValue(ALL)
    render(<MandateList filter={filter} />)
    await screen.findAllByRole('link', { name: /^Lihat detail/ })
    expect(ids()).toEqual(expected)
  })

  it('keeps a passed deadline apart from a finished mandate by its tag', async () => {
    api.listMandates.mockResolvedValue(ALL)
    render(<MandateList filter="selesai" />)
    expect(await screen.findByText('Lewat tenggat')).toBeTruthy()
    expect(screen.getByText('Selesai')).toBeTruthy()
  })

  it('shows kilos won on the card, without those only leading', async () => {
    api.listMandates.mockResolvedValue([ALL[0]])
    const { container } = render(<MandateList />)
    await screen.findByText(/^Menang/)
    expect(container.querySelector<HTMLElement>('.bg-accent')!.style.width).toBe('25%')
  })
})

describe('agent home', () => {
  it('adds up active mandates only and lists only those', async () => {
    api.listMandates.mockResolvedValue([ALL[0], mandate('g', 'active', { budget_total: '500000' }), ALL[1]])
    render(<MandateHome />)
    expect(await screen.findByText('Rp1.500.000')).toBeTruthy()
    expect(screen.getByText('2 mandat')).toBeTruthy()
    expect(ids()).toEqual(['a', 'g'])
  })

  it('says so and offers a retry when the mandates cannot be loaded', async () => {
    api.listMandates.mockRejectedValue(new Error('down'))
    render(<MandateHome />)
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Coba lagi' })).toBeTruthy()
  })
})
