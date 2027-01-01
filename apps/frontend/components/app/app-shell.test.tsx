// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const path = vi.hoisted(() => ({ now: '/marketplace' }))
vi.mock('next/navigation', () => ({
  usePathname: () => path.now,
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }),
}))
const api = vi.hoisted(() => ({ listProposals: vi.fn(async () => [] as unknown[]) }))
vi.mock('@/lib/api/agent', () => api)

import { AppShell } from './app-shell'

afterEach(() => {
  cleanup()
  path.now = '/marketplace'
  api.listProposals.mockReset().mockResolvedValue([])
})

const labels = (name: string) =>
  Array.from(screen.getByRole('navigation', { name }).querySelectorAll('a')).map((link) => link.textContent)

const session = (role: string) => ({ id: 'x', role, name: 'Dewi', username: 'dewi' })

describe('AppShell language', () => {
  it('gives a buyer the Indonesian menu', () => {
    render(<AppShell session={session('buyer')}>x</AppShell>)
    expect(labels('Menu utama')).toEqual(['Pasar Lelang', 'Agen', 'Preferensi', 'Profil'])
    expect(labels('Menu utama, ponsel')).toEqual(['Pasar Lelang', 'Agen', 'Preferensi', 'Profil'])
    expect(screen.getByRole('button', { name: 'Keluar' })).toBeTruthy()
    expect(screen.getByText(/Pembeli/)).toBeTruthy()
  })

  it('shows the operator menu in Indonesian', () => {
    render(<AppShell session={session('operator')}>x</AppShell>)
    expect(labels('Menu utama')).toEqual(['Kenali ikan', 'Lot Anda', 'Profil'])
    expect(screen.getByRole('button', { name: 'Keluar' })).toBeTruthy()
  })

  it('shows a visitor the Indonesian menu', () => {
    render(<AppShell session={null}>x</AppShell>)
    expect(labels('Menu utama')).toEqual(['Pasar Lelang', 'Masuk'])
  })
})

describe('AppShell layout', () => {
  it('links a buyer to the queue with its count and to the mandate list', async () => {
    api.listProposals.mockResolvedValue([{}, {}])
    render(<AppShell session={session('buyer')}>x</AppShell>)
    const queue = await screen.findByRole('link', { name: /Antrean persetujuan.*2 usulan menunggu persetujuan/ })
    expect(queue.getAttribute('href')).toBe('/agent/approvals')
    expect(screen.getByRole('link', { name: 'Mandat Anda' }).getAttribute('href')).toBe('/agent/mandates')
    expect(api.listProposals).toHaveBeenCalledTimes(1)
  })

  it('does not ask for proposals for an operator or a visitor', () => {
    render(<AppShell session={session('operator')}>x</AppShell>)
    render(<AppShell session={null}>x</AppShell>)
    expect(api.listProposals).not.toHaveBeenCalled()
    expect(screen.queryByRole('link', { name: 'Mandat Anda' })).toBeNull()
  })

  it.each([
    ['/agent/new', 'Buat mandat'],
    ['/agent/approvals', 'Antrean persetujuan'],
    ['/agent/mandates', 'Mandat Anda'],
    ['/agent/some-id', 'Detail mandat'],
  ])('swaps the phone menu for a back arrow on %s', (now, title) => {
    path.now = now
    render(<AppShell session={session('buyer')}>x</AppShell>)
    const back = screen.getByRole('link', { name: 'Kembali ke Agen' })
    expect(back.getAttribute('href')).toBe('/agent')
    expect(back.parentElement?.textContent).toBe(title)
    expect(screen.queryByRole('navigation', { name: 'Menu utama, ponsel' })).toBeNull()
    expect(screen.getByRole('link', { name: 'Agen' }).getAttribute('aria-current')).toBe('page')
  })
})
