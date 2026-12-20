'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { Fish, Gavel, SquaresFour, User, Sliders } from '@phosphor-icons/react/dist/ssr'
import { AgentBadge } from '@/components/agent/agent-badge'
import { ID } from '@/lib/agent/strings'
import { BUYER } from '@/lib/buyer/strings'
import { SHARED, type Lang } from '@/lib/strings/shared'
import { SignOutButton } from '@/components/auth/sign-out-button'
import { Logo } from '@/components/common/logo'
import { ThemeToggle } from '@/components/common/theme-toggle'
import { Z } from '@/lib/z'

export interface Session {
  id: string
  role: string
  name: string
  username: string
}

const OPERATOR_TABS = [
  { href: '/operator', label: 'Identify', icon: Fish },
  { href: '/operator/lots', label: 'My lots', icon: SquaresFour },
  { href: '/account', label: 'Account', icon: User },
]

// The gavel: the agent's whole job is bids on auctions.
const BUYER_TABS = [
  { href: '/marketplace', label: BUYER.nav.marketplace, icon: SquaresFour },
  { href: '/agent', label: ID.nav.agent, icon: Gavel },
  { href: '/preferences', label: BUYER.nav.preferences, icon: Sliders },
  { href: '/account', label: BUYER.nav.account, icon: User },
]

/** Signed out: the marketplace is public, everything else needs an account. */
const GUEST_TABS = [
  { href: '/marketplace', label: BUYER.nav.marketplace, icon: SquaresFour },
  { href: '/account', label: SHARED.id.shell.signIn, icon: User },
]

/** The agent tab covers its sub-pages; the others match their own path only. */
function isActive(pathname: string, href: string): boolean {
  const path = href.split('?')[0]
  return path === '/agent' ? pathname === path || pathname.startsWith('/agent/') : pathname === path
}

/** Clears the fixed phone tab bar, which otherwise sits over the last rows of every page. */
const PAGE = 'mx-auto w-full max-w-[1200px] px-4 pb-28 pt-6 lg:px-8 lg:pb-16'

/**
 * The capture screen is a viewport-height column with its own bottom bar, so
 * the shell's vertical padding would push it past the fold and give the page a
 * scrollbar it should never have.
 */
const FLUSH = 'mx-auto w-full max-w-[1200px] px-4 lg:px-8'
const FLUSH_ROUTES = ['/operator']

export function AppShell({
  children,
  session,
}: {
  children: React.ReactNode
  session?: Session | null
}) {
  const pathname = usePathname()
  // Role comes from the session, never from the URL: the pathname says which
  // page you opened, not who you are signed in as.
  const tabs = session
    ? session.role === 'operator'
      ? OPERATOR_TABS
      : BUYER_TABS
    : GUEST_TABS

  // Operators work in English; buyers and visitors read Indonesian.
  const lang: Lang = session?.role === 'operator' ? 'en' : 'id'
  const T = SHARED[lang].shell

  return (
    <>
      <header
        lang={lang}
        className="sticky top-0 border-b border-line bg-surface pt-[env(safe-area-inset-top)]"
        style={{ zIndex: Z.nav }}
      >
        <div className="mx-auto flex h-14 w-full max-w-[1200px] items-center justify-between gap-4 px-4 lg:px-8">
          {/* The wordmark is the way back to the marketing site. */}
          <Link href="/" className="text-h3 flex min-h-11 items-center text-ink">
            <Logo />
          </Link>

          {/* The tab bar below is phone-only, so without this the app has no
              navigation at all above 1024px. */}
          <nav className="hidden items-center gap-1 lg:flex" aria-label={T.nav}>
            {tabs.map((tab) => {
              const active = isActive(pathname, tab.href)
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  aria-current={active ? 'page' : undefined}
                  className={[
                    'text-body-sm flex min-h-11 items-center rounded-full px-3',
                    active ? 'text-ink' : 'text-ink-muted hover:text-ink',
                  ].join(' ')}
                >
                  {tab.label}
                  {tab.href === '/agent' && <AgentBadge />}
                </Link>
              )
            })}
          </nav>

          <div className="flex items-center gap-1">
            {session ? (
              <>
                <Link
                  href="/account"
                  className="text-body-sm flex min-h-11 min-w-0 items-center px-2 text-ink-muted hover:text-ink"
                >
                  <span className="max-w-[40vw] truncate text-ink">{session.name}</span>
                  <span className="hidden whitespace-nowrap sm:inline">
                    &nbsp;· {T.roles[session.role] ?? session.role}
                  </span>
                </Link>
                <SignOutButton compact lang={lang} />
              </>
            ) : (
              <Link
                href="/account"
                className="text-body-sm flex min-h-11 items-center px-2 text-ink-muted hover:text-ink"
              >
                {T.signIn}
              </Link>
            )}
            <ThemeToggle lang={lang} />
          </div>
        </div>
      </header>

      <main className={FLUSH_ROUTES.includes(pathname) ? FLUSH : PAGE}>{children}</main>

      <nav
        lang={lang}
        className="fixed inset-x-0 bottom-0 flex border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] lg:hidden"
        style={{ zIndex: Z.nav }}
        aria-label={T.navPhone}
      >
        {tabs.map((tab) => {
          const Icon = tab.icon
          const active = isActive(pathname, tab.href)
          return (
            <Link
              key={tab.href}
              href={tab.href}
              aria-current={active ? 'page' : undefined}
              className={[
                'flex min-h-14 flex-1 flex-col items-center justify-center gap-1 text-body-sm',
                active ? 'text-ink' : 'text-ink-muted',
              ].join(' ')}
            >
              <span className="relative">
                <Icon size={20} aria-hidden />
                {tab.href === '/agent' && <AgentBadge floating />}
              </span>
              {tab.label}
            </Link>
          )
        })}
      </nav>
    </>
  )
}
