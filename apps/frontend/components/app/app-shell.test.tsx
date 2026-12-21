// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('next/navigation', () => ({
  usePathname: () => '/marketplace',
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }),
}))
vi.mock('@/components/agent/agent-badge', () => ({ AgentBadge: () => null }))

import { AppShell } from './app-shell'

afterEach(cleanup)

const labels = (name: string) =>
  Array.from(screen.getByRole('navigation', { name }).querySelectorAll('a')).map((link) => link.textContent)

const session = (role: string) => ({ id: 'x', role, name: 'Dewi', username: 'dewi' })

describe('AppShell language', () => {
  it('gives a buyer the Indonesian menu', () => {
    render(<AppShell session={session('buyer')}>x</AppShell>)
    expect(labels('Menu utama')).toEqual(['Marketplace', 'Agen', 'Profil belanja', 'Akun'])
    expect(labels('Menu utama, ponsel')).toEqual(['Marketplace', 'Agen', 'Profil belanja', 'Akun'])
    expect(screen.getByRole('button', { name: 'Keluar' })).toBeTruthy()
    expect(screen.getByText(/Pembeli/)).toBeTruthy()
  })

  it('keeps the operator menu in English', () => {
    render(<AppShell session={session('operator')}>x</AppShell>)
    expect(labels('Primary')).toEqual(['Identify', 'My lots', 'Account'])
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeTruthy()
  })

  it('shows a visitor the Indonesian menu', () => {
    render(<AppShell session={null}>x</AppShell>)
    expect(labels('Menu utama')).toEqual(['Marketplace', 'Masuk'])
  })
})
