import { SignOutButton } from '@/components/auth/sign-out-button'
import type { Session } from '@/lib/api/auth'
import { SHARED, type Lang } from '@/lib/strings/shared'

export function AccountSummary({ session, lang }: { session: Session; lang: Lang }) {
  const T = SHARED[lang].account
  return (
    <section className="flex max-w-md flex-col gap-6">
      <dl className="flex flex-col gap-4 rounded-[var(--radius-card)] border border-line bg-surface p-4">
        <div className="flex flex-col gap-1">
          <dt className="text-label text-ink-muted">{T.name}</dt>
          <dd className="text-h3 text-ink">{session.name}</dd>
        </div>
        <div className="flex flex-col gap-1">
          <dt className="text-label text-ink-muted">{T.role}</dt>
          <dd className="text-body text-ink">{T.roles[session.role] ?? session.role}</dd>
        </div>
        <div className="flex flex-col gap-1">
          <dt className="text-label text-ink-muted">{T.username}</dt>
          <dd className="text-body font-mono text-ink">{session.username}</dd>
        </div>
      </dl>
      {/* The sidebar has it on a desktop. */}
      <div className="lg:hidden">
        <SignOutButton block lang={lang} />
      </div>
    </section>
  )
}
