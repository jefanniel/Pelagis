import { AccountSummary } from '@/components/auth/account-summary'
import { LoginForm } from '@/components/auth/login-form'
import { WonLots } from '@/components/buyer/won-lots'
import { ACCOUNT } from '@/lib/account/strings'
import type { Session } from '@/lib/api/auth'
import { getMeAsServer } from '@/lib/api/server'
import { SHARED, type Lang } from '@/lib/strings/shared'

export default async function AccountPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string }>
}) {
  const { next } = await searchParams
  // Read the cookie session here, so someone already signed in sees their
  // account instead of being asked to sign in again every time they come back.
  let session: Session | null = null
  try {
    session = await getMeAsServer()
  } catch {
    // Signed out, or the API is down. The page renders the sign-in form.
  }

  if (!session) {
    return (
      // Centred as a card: signing in is the only thing on this page.
      <div lang="id" className="mx-auto flex w-full max-w-md flex-col py-6 sm:py-12">
        <h1 className="text-h1 text-center text-ink">{ACCOUNT.title}</h1>
        <p className="text-body mt-2 text-center text-ink-muted">{ACCOUNT.intro}</p>
        <LoginForm next={next} />
      </div>
    )
  }

  // Operators work in English; buyers read Indonesian.
  const lang: Lang = session.role === 'operator' ? 'en' : 'id'
  return (
    <div lang={lang}>
      {/* The shell shows this title in the top bar. */}
      <h1 className="sr-only">{SHARED[lang].account.title}</h1>
      <AccountSummary session={session} lang={lang} />
      {/* Won lots load themselves from the buyer-scoped endpoint. */}
      {session.role === 'buyer' && <WonLots />}
    </div>
  )
}
