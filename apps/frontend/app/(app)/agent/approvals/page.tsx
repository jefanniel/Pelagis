import type { Metadata } from 'next'
import { ApprovalQueue } from '@/components/agent/approval-queue'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.queue.title} · Pelagis` }

// Where a push notification lands (apps/main_api/agent/push.py QUEUE_URL).
export default async function ApprovalsPage() {
  await requireRole('buyer', '/agent/approvals')
  return (
    <div lang="id" className="mx-auto flex max-w-[640px] flex-col gap-6">
      <header>
        {/* On a phone the shell shows this title beside the back arrow. */}
        <h1 className="text-h1 text-ink max-lg:sr-only">{ID.queue.title}</h1>
        <p className="text-body-sm mt-1 max-w-[56ch] text-ink-muted">{ID.queue.intro}</p>
      </header>
      <ApprovalQueue />
    </div>
  )
}
