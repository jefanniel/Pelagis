'use client'

import { useEffect } from 'react'
import { ID } from '@/lib/agent/strings'
import { usePoll } from '@/lib/agent/use-poll'
import { listProposals, type Proposal } from '@/lib/api/agent'

const POLL_MS = 30_000

/** Counts the buyer's waiting proposals for the shell. Renders nothing; mount it for buyers only. */
export function PendingProposals({ onCount }: { onCount: (n: number) => void }) {
  const { data } = usePoll<Proposal[]>(fetchPending, POLL_MS)
  const n = data?.length ?? 0
  useEffect(() => onCount(n), [n, onCount])
  return null
}

/**
 * The number of proposals waiting for the buyer. It is how the queue stays
 * visible when notifications are off (spec section 9). Nothing at zero or when
 * the count cannot be read.
 */
export function AgentBadge({ count, floating = false }: { count: number; floating?: boolean }) {
  if (count === 0) return null
  return (
    <span
      className={[
        'text-num-sm inline-flex min-w-5 items-center justify-center rounded-full bg-accent px-1.5 leading-5 text-accent-ink',
        floating ? 'absolute -right-2 -top-1' : 'ml-auto',
      ].join(' ')}
    >
      <span aria-hidden>{count}</span>
      <span className="sr-only">{ID.nav.pendingBadge(count)}</span>
    </span>
  )
}

function fetchPending() {
  return listProposals({ status: 'pending' })
}
