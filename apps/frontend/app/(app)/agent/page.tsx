import type { Metadata } from 'next'
import Link from 'next/link'
import { MandateList } from '@/components/agent/mandate-list'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.mandates.title} · Pelagis` }

export default async function AgentPage() {
  await requireRole('buyer', '/agent')
  return (
    <div lang="id" className="mx-auto flex max-w-[640px] flex-col gap-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          {/* The shell shows this title in the top bar. */}
          <h1 className="sr-only">{ID.mandates.title}</h1>
          <p className="text-body-sm max-w-[52ch] text-ink-muted">{ID.mandates.intro}</p>
        </div>
        <Link
          href="/agent/new"
          className="text-body-sm inline-flex h-11 shrink-0 items-center justify-center rounded-full border border-line-strong px-5 font-medium text-ink hover:border-ink-faint hover:bg-bg-sunken"
        >
          {ID.mandates.create}
        </Link>
      </header>
      <Link href="/agent/approvals" className="text-body-sm inline-flex min-h-11 items-center self-start text-ink underline underline-offset-4">
        {ID.queue.title}
      </Link>
      <MandateList />
    </div>
  )
}
