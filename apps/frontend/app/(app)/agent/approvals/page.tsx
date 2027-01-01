import type { Metadata } from 'next'
import { AllApprovals } from '@/components/agent/all-approvals'
import { PageHead } from '@/components/agent/parts'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.queue.title} · Pelagis` }

// Where a push notification lands (apps/main_api/agent/push.py QUEUE_URL).
export default async function ApprovalsPage() {
  await requireRole('buyer', '/agent/approvals')
  return (
    <div lang="id" className="flex flex-col gap-5">
      <h1 className="sr-only">{ID.queue.title}</h1>
      <PageHead title={ID.queue.title} />
      <p className="text-body-sm max-w-[70ch] text-ink-muted">{ID.queue.intro}</p>
      <AllApprovals />
    </div>
  )
}
