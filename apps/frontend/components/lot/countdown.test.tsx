// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Countdown } from './countdown'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

it('renders on a device so slow that every clock read differs', () => {
  // React re-reads the clock after each render; a new value every time is an
  // endless update loop, which took the whole lot page down.
  let clock = Date.parse('2026-12-19T00:00:00.000Z')
  vi.spyOn(Date, 'now').mockImplementation(() => (clock += 2))
  const { container } = render(<Countdown endsAt="2026-12-19T03:12:30Z" />)
  expect(container.textContent).toBe('3h 12m')
})
