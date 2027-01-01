// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import * as icons from './icons'

afterEach(cleanup)

describe('the design icons', () => {
  it.each(Object.entries(icons))('%s takes its colour from the text and passes its props on', (_, Icon) => {
    const { container } = render(<Icon size={18} className="text-accent-bright" aria-hidden />)
    const svg = container.querySelector('svg')!
    expect(svg.getAttribute('fill')).toBe('currentColor')
    expect(svg.getAttribute('width')).toBe('18')
    expect(svg.getAttribute('aria-hidden')).toBe('true')
    expect(svg.getAttribute('class')).toBe('text-accent-bright')
    expect(container.innerHTML).not.toMatch(/#fbfbfb/i)
  })

  it('gives each cancel icon its own mask, so two on a page do not share one', () => {
    const { container } = render(
      <>
        <icons.CancelMandateIcon />
        <icons.CancelMandateIcon />
      </>
    )
    const [a, b] = [...container.querySelectorAll('mask')].map((mask) => mask.id)
    expect(a).not.toBe(b)
  })
})
