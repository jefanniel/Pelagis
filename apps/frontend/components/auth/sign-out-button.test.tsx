// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const order: string[] = []
const push = vi.hoisted(() => ({ disablePush: vi.fn() }))
const auth = vi.hoisted(() => ({ logout: vi.fn() }))
vi.mock('@/lib/agent/push', () => push)
vi.mock('@/lib/api/auth', () => auth)
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }) }))

import { SignOutButton } from './sign-out-button'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  order.length = 0
})

describe('SignOutButton (finding 14)', () => {
  it('removes this device from push before the session ends', async () => {
    push.disablePush.mockImplementation(async () => void order.push('push'))
    auth.logout.mockImplementation(async () => (order.push('logout'), { ok: true }))
    render(<SignOutButton />)
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(order).toEqual(['push', 'logout']))
  })

  it('signs out even when push cannot be turned off', async () => {
    push.disablePush.mockRejectedValue(new Error('no service worker'))
    auth.logout.mockResolvedValue({ ok: true })
    render(<SignOutButton />)
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(auth.logout).toHaveBeenCalled())
  })
})
