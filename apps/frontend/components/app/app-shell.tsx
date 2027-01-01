'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useState } from 'react'
import {
  Fish,
  SignIn,
  SquaresFour,
  Storefront,
} from '@phosphor-icons/react/dist/ssr'
import type { Icon } from '@phosphor-icons/react'
import { AgentBadge, PendingProposals } from '@/components/agent/agent-badge'
import { ID } from '@/lib/agent/strings'
import { BUYER } from '@/lib/buyer/strings'
import { OPERATOR } from '@/lib/operator/strings'
import { SHARED } from '@/lib/strings/shared'
import { SignOutButton } from '@/components/auth/sign-out-button'
import {
  AgentIcon,
  ArrowLeftIcon,
  MandateIcon,
  PreferencesIcon,
  ProfileIcon,
  ProposalIcon,
} from '@/components/common/icons'
import { Logo } from '@/components/common/logo'
import { Z } from '@/lib/z'

export interface Session {
  id: string
  role: string
  name: string
  username: string
}

const OPERATOR_TABS = [
  { href: '/operator', label: OPERATOR.nav.identify, icon: Fish },
  { href: '/operator/lots', label: OPERATOR.nav.lots, icon: SquaresFour },
  { href: '/account', label: BUYER.nav.account, icon: ProfileIcon },
]

// The shop icon stays: the design's own icon here is a lifebuoy, which reads as "help".
// The gavel: the agent's whole job is bids on auctions.
const BUYER_TABS = [
  { href: '/marketplace', label: BUYER.nav.marketplace, icon: Storefront },
  { href: '/agent', label: ID.nav.agent, icon: AgentIcon },
  { href: '/preferences', label: BUYER.nav.preferences, icon: PreferencesIcon },
  { href: '/account', label: BUYER.nav.account, icon: ProfileIcon },
]

/** Signed out: the marketplace is public, everything else needs an account. */
const GUEST_TABS = [
  { href: '/marketplace', label: BUYER.nav.marketplace, icon: Storefront },
  { href: '/account', label: SHARED.id.shell.signIn, icon: SignIn },
]

/** Agent and marketplace tabs cover their sub-pages; the others match their own path only. */
function isActive(pathname: string, href: string): boolean {
  if (pathname === href) return true
  return (href === '/agent' || href === '/marketplace') && pathname.startsWith(`${href}/`)
}

/**
 * Agent pages below the agent home. On a phone they get a back arrow and their
 * own title, and give the space of the tab bar to the content.
 */
function agentSubPage(pathname: string): string | null {
  if (!pathname.startsWith('/agent/')) return null
  if (pathname === '/agent/new') return ID.create.title
  if (pathname === '/agent/approvals') return ID.queue.title
  if (pathname === '/agent/mandates') return ID.mandates.listTitle
  return ID.status.title
}

/** Clears the fixed phone tab bar, which otherwise sits over the last rows of every page. */
const PAGE = 'mx-auto w-full px-4 pb-28 pt-6 lg:px-6 lg:pb-16'

/**
 * The capture screen is a viewport-height column with its own bottom bar, so
 * the shell's vertical padding would push it past the fold and give the page a
 * scrollbar it should never have.
 */
const FLUSH = 'mx-auto w-full px-4 lg:px-6'
const FLUSH_ROUTES = ['/operator']

export function AppShell({
  children,
  session,
}: {
  children: React.ReactNode
  session?: Session | null
}) {
  const pathname = usePathname()
  const [pending, setPending] = useState(0)
  // Role comes from the session, never from the URL: the pathname says which
  // page you opened, not who you are signed in as.
  const buyer = session != null && session.role !== 'operator'
  const tabs = session ? (buyer ? BUYER_TABS : OPERATOR_TABS) : GUEST_TABS

  const T = SHARED.id.shell

  const onAgent = buyer && isActive(pathname, '/agent')
  const section = onAgent ? ID.mandates.title : tabs.find((tab) => isActive(pathname, tab.href))?.label
  // Agent pages are boards of cards and panels, so they use the width of a large screen.
  const width = onAgent ? 'max-w-[1600px]' : 'max-w-[1200px]'
  const subPage = buyer ? agentSubPage(pathname) : null

  return (
    <>
      {/* One poll feeds every badge. Keyed, so a new sign-in starts from zero. */}
      {buyer && <PendingProposals key={session.id} onCount={setPending} />}

      <aside
        lang="id"
        className="fixed inset-y-0 left-0 hidden w-[268px] flex-col border-r border-line bg-bg lg:flex"
        style={{ zIndex: Z.nav }}
      >
        {/* The wordmark is the way back to the marketing site. */}
        <div className="flex h-20 shrink-0 items-center border-b border-line px-6">
          <Link href="/" className="flex min-h-11 items-center text-[1.5rem] text-ink">
            <Logo />
          </Link>
        </div>

        <nav className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto px-4 py-6" aria-label={T.nav}>
          <p className="text-body-sm px-2 pb-2 text-ink-muted" aria-hidden>
            {T.menu}
          </p>
          {tabs.map((tab) => {
            const Icon = tab.icon
            const active = isActive(pathname, tab.href)
            return (
              <Link
                key={tab.href}
                href={tab.href}
                aria-current={active ? 'page' : undefined}
                className={[
                  'text-body flex min-h-12 items-center gap-3 rounded-[var(--radius-input)] px-4 transition-colors',
                  active ? 'font-medium text-ink' : 'text-ink-muted hover:bg-bg-sunken hover:text-ink',
                ].join(' ')}
              >
                <Icon
                  size={22}
                  weight="fill"
                  className={active ? 'text-accent-bright' : 'text-ink-faint'}
                  aria-hidden
                />
                {tab.label}
                {tab.href === '/agent' && <AgentBadge count={pending} />}
              </Link>
            )
          })}
        </nav>

        {session && (
          <div className="flex shrink-0 flex-col gap-3 border-t border-line p-4">
            <div className="min-w-0 px-2">
              <p className="text-body truncate font-medium text-ink" title={session.name}>
                {session.name}
              </p>
              <p className="text-body-sm text-ink-muted">{T.roles[session.role] ?? session.role}</p>
            </div>
            <SignOutButton block lang="id" />
          </div>
        )}
      </aside>

      <div className="lg:pl-[268px]">
        <header
          lang="id"
          className="sticky top-0 border-b border-line bg-bg pt-[env(safe-area-inset-top)]"
          style={{ zIndex: Z.nav }}
        >
          {subPage && (
            <div className="flex h-16 items-center gap-1 px-2 lg:hidden">
              <Link
                href="/agent"
                aria-label={ID.nav.back}
                className="grid size-11 shrink-0 place-items-center rounded-full text-ink hover:bg-bg-sunken"
              >
                <ArrowLeftIcon size={24} aria-hidden />
              </Link>
              <p className="text-h3 truncate text-ink">{subPage}</p>
            </div>
          )}
          <div
            className={[
              'mx-auto h-16 w-full items-center justify-between gap-4 px-4 lg:h-20 lg:px-6',
              width,
              subPage ? 'hidden lg:flex' : 'flex',
            ].join(' ')}
          >
            {/* A visitor on a phone sees whose app this is; the sidebar says it on a desktop. */}
            {!session && (
              <Link href="/" className="text-h3 flex min-h-11 items-center text-ink lg:hidden">
                <Logo />
              </Link>
            )}
            <div className={session ? 'min-w-0' : 'hidden min-w-0 lg:block'}>
              <p className="text-h3 truncate text-ink lg:text-[1.5rem]">{section ?? 'Pelagis'}</p>
              {onAgent && <p className="text-body-sm truncate text-ink-muted">{ID.nav.tagline}</p>}
            </div>
            {buyer && (
              <div className="flex shrink-0 items-center gap-2 lg:gap-3">
                <IconLink href="/agent/approvals" label={ID.queue.title} icon={ProposalIcon} pathname={pathname}>
                  <AgentBadge floating count={pending} />
                </IconLink>
                <IconLink href="/agent/mandates" label={ID.mandates.listTitle} icon={MandateIcon} pathname={pathname} />
              </div>
            )}
          </div>
        </header>

        <main className={`${FLUSH_ROUTES.includes(pathname) ? FLUSH : PAGE} ${width}`}>{children}</main>
      </div>

      {!subPage && (
        <nav
          lang="id"
          className="fixed inset-x-0 bottom-0 flex border-t border-line bg-bg pb-[env(safe-area-inset-bottom)] lg:hidden"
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
                  'flex min-h-14 min-w-0 flex-1 flex-col items-center justify-center gap-1 text-[0.8125rem]',
                  active ? 'font-medium text-ink' : 'text-ink-muted',
                ].join(' ')}
              >
                <span className="relative">
                  <Icon
                    size={22}
                    weight="fill"
                    className={active ? 'text-accent-bright' : 'text-ink-faint'}
                    aria-hidden
                  />
                  {tab.href === '/agent' && <AgentBadge floating count={pending} />}
                </span>
                {tab.label}
              </Link>
            )
          })}
        </nav>
      )}
    </>
  )
}

/** A round icon button with its name in a tooltip, on hover and on keyboard focus. */
function IconLink({
  href,
  label,
  icon: Icon,
  pathname,
  children,
}: {
  href: string
  label: string
  icon: Icon
  pathname: string
  children?: React.ReactNode
}) {
  const active = pathname === href
  return (
    <Link
      href={href}
      aria-current={active ? 'page' : undefined}
      className={[
        'group relative grid size-11 place-items-center rounded-full border hover:bg-bg-sunken',
        active ? 'border-accent-bright text-accent-bright' : 'border-line-strong text-ink',
      ].join(' ')}
    >
      <Icon size={20} weight="fill" aria-hidden />
      <span className="sr-only">{label}</span>
      {children}
      <span
        aria-hidden
        className="text-label pointer-events-none absolute right-0 top-full mt-2 hidden whitespace-nowrap rounded-[var(--radius-input)] border border-line-strong bg-surface-raised px-3 py-1.5 text-ink group-hover:block group-focus-visible:block"
      >
        {label}
      </span>
    </Link>
  )
}
