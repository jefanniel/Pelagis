import type { Metadata } from 'next'
import { MandateHome } from '@/components/agent/mandate-home'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.mandates.title} · Pelagis` }

export default async function AgentPage() {
  await requireRole('buyer', '/agent')
  return (
    <div lang="id">
      {/* The shell shows this title in the top bar. */}
      <h1 className="sr-only">{ID.mandates.title}</h1>
      <MandateHome />
    </div>
  )
}
