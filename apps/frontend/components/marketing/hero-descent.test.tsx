// @vitest-environment jsdom
import { act } from 'react'
import { hydrateRoot } from 'react-dom/client'
import { renderToString } from 'react-dom/server'
import { afterEach, expect, it, vi } from 'vitest'
import { HeroDescent } from './hero-descent'

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

it('matches the server HTML for a visitor who prefers reduced motion, then holds still', async () => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query.includes('reduce'), media: query, addEventListener: () => {}, removeEventListener: () => {},
    addListener: () => {}, removeListener: () => {},
  }))
  const box = document.createElement('div')
  box.innerHTML = renderToString(<HeroDescent />)
  document.body.append(box)
  expect(box.querySelector('.sticky')).not.toBeNull()

  const recovered = vi.fn()
  await act(async () => {
    hydrateRoot(box, <HeroDescent />, { onRecoverableError: recovered })
  })
  expect(recovered).not.toHaveBeenCalled()
  expect(box.querySelector('.sticky')).toBeNull()
})
