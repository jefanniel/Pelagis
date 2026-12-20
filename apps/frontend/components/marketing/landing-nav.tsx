'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { List, X } from '@phosphor-icons/react/dist/ssr'
import { Logo } from '@/components/common/logo'
import { LANDING } from '@/lib/marketing/strings'

const T = LANDING.nav

const LINKS = [
  { href: '#platform', label: T.gap },
  { href: '#flow', label: T.agent },
  { href: '#buyers', label: T.buyers },
  { href: '#operators', label: T.operators },
  { href: '#knowledge', label: T.cards },
]

const PRODUCT = [
  { href: '/marketplace', label: T.marketplace },
  { href: '/operator', label: T.operatorApp },
]

export function LandingNav() {
  const [open, setOpen] = useState(false)

  useEffect(() => {
    if (!open) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = previous
      window.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    // No blur while the menu button is in use: a backdrop filter would hold the
    // fixed menu panel inside the header.
    <header className="sticky top-0 z-40 bg-abyss-950/92 xl:backdrop-blur-xl">
      <div className="mx-auto flex h-[60px] w-full max-w-[1200px] items-center gap-3 px-4 lg:h-[68px] lg:px-8">
        <Link href="/" className="flex min-h-11 items-center text-[1.0625rem]">
          <Logo />
        </Link>

        <nav className="text-body-sm ml-auto hidden items-center gap-1 whitespace-nowrap xl:flex" aria-label={T.label}>
          {LINKS.map((link) => (
            <a key={link.href} className="flex min-h-11 items-center px-3" href={link.href}>
              {link.label}
            </a>
          ))}
          <span aria-hidden className="mx-2 h-5 w-px bg-abyss-800" />
          {PRODUCT.map((link) => (
            <Link key={link.href} className="flex min-h-11 items-center px-3" href={link.href}>
              {link.label}
            </Link>
          ))}
        </nav>

        {/* The CTA never hides behind the menu: it is the one action the page asks for. */}
        <Link
          href="/account"
          className="text-body-sm ml-auto inline-flex min-h-11 items-center justify-center rounded-full bg-accent px-5 font-medium whitespace-nowrap text-accent-ink xl:ml-6"
        >
          <span className="sm:hidden">{T.signIn}</span>
          <span className="hidden sm:inline">{LANDING.signInOrRegister}</span>
        </Link>

        <button
          type="button"
          className="grid size-11 place-items-center xl:hidden"
          aria-label={open ? T.closeMenu : T.openMenu}
          aria-expanded={open}
          aria-controls="landing-menu"
          onClick={() => setOpen((value) => !value)}
        >
          {open ? <X size={22} /> : <List size={22} />}
        </button>
      </div>

      {/* Without this the trigger was decorative and phones had no navigation
          at all: the link row is hidden below xl. */}
      {open && (
        <div
          id="landing-menu"
          className="fixed inset-x-0 top-[60px] bottom-0 overflow-y-auto bg-abyss-950 px-4 pb-10 lg:top-[68px] xl:hidden"
        >
          <nav aria-label={T.labelPhone} className="flex flex-col">
            {LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                onClick={() => setOpen(false)}
                className="text-h3 flex min-h-14 items-center border-b border-abyss-900"
              >
                {link.label}
              </a>
            ))}
            {PRODUCT.map((link) => (
              <Link
                key={link.href}
                href={link.href}
                onClick={() => setOpen(false)}
                className="text-h3 flex min-h-14 items-center border-b border-abyss-900 text-accent"
              >
                {link.label}
              </Link>
            ))}
          </nav>
        </div>
      )}
    </header>
  )
}
