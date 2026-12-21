// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { Mandate } from '@/lib/api/agent'
import { ProgressBar } from './mandate-view'

afterEach(cleanup)

function mandate(won: string, leading: string, pending: string, remaining: string): Mandate {
  return {
    target_kg: '50.000',
    progress: { kg_won: won, kg_leading: leading, kg_pending: pending, remaining_kg: remaining },
  } as Mandate
}

describe('kilos still uncovered', () => {
  // Number and unit are joined by a no-break space.
  const row = () => screen.getByText('Belum tercakup').parentElement?.textContent?.replace(/\s/g, ' ')

  it('shows what is left while the target is not covered', () => {
    render(<ProgressBar m={mandate('20.000', '0.000', '0.000', '30.000')} />)
    expect(row()).toBe('Belum tercakup30 kg')
  })

  it.each(['0.000', '-10.000'])('says the target is covered, and by how much over (remaining_kg %s)', (remaining) => {
    const { container } = render(<ProgressBar m={mandate('20.000', '25.000', '15.000', remaining)} />)
    expect(screen.getByText('Target tercakup, lebih 10 kg')).toBeTruthy()
    expect(container.textContent).not.toMatch(/Belum tercakup|-\d/)
  })

  it('counts proposals still waiting for approval, without a negative rest', () => {
    const { container } = render(<ProgressBar m={mandate('0.000', '0.000', '60.000', '0.000')} />)
    expect(screen.getByText('Target tercakup, lebih 10 kg')).toBeTruthy()
    expect(container.textContent).not.toMatch(/Belum tercakup|-\d/)
  })

  it('shows 0 kg when the target is covered exactly', () => {
    render(<ProgressBar m={mandate('50.000', '0.000', '0.000', '0.000')} />)
    expect(row()).toBe('Belum tercakup0 kg')
  })
})
