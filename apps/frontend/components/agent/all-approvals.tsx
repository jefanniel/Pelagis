'use client'

import { usePoll } from '@/lib/agent/use-poll'
import { listMandates, type Mandate } from '@/lib/api/agent'
import { ApprovalQueue } from './approval-queue'

/** The queue over every mandate, each proposal under the mandate it is for. */
export function AllApprovals() {
  // The headings only. The queue works without them, so a failure here stays quiet.
  const { data } = usePoll<Mandate[]>(listMandates, 30_000)
  return <ApprovalQueue mandates={data ?? []} />
}
