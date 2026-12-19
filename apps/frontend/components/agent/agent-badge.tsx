'use client'

import { ID } from '@/lib/agent/strings'
import { usePoll } from '@/lib/agent/use-poll'
import { listProposals, type Proposal } from '@/lib/api/agent'

const POLL_MS = 30_000

/**
 * The number of proposals waiting for the buyer, on the Agen tab. It is how the
 * queue stays visible when notifications are off (spec section 9). Rendered
 * only for buyers; nothing at zero or when the count cannot be read.
 */
export function AgentBadge({ floating = false }: { floating?: boolean }) {
  const { data } = usePoll<Proposal[]>(fetchPending, POLL_MS)
  const n = data?.length ?? 0
  if (n === 0) return null
  return (
    <span
      className={[
        'text-num-sm inline-flex min-w-5 items-center justify-center rounded-full bg-accent px-1.5 leading-5 text-accent-ink',
        floating ? 'absolute -right-3 -top-2' : 'ml-1.5',
      ].join(' ')}
    >
      <span aria-hidden>{n}</span>
      <span className="sr-only">{ID.nav.pendingBadge(n)}</span>
    </span>
  )
}

function fetchPending() {
  return listProposals({ status: 'pending' })
}
