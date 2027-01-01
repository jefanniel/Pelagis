import type { Metadata } from 'next'
import { MandateList } from '@/components/agent/mandate-list'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.mandates.listTitle} · Pelagis` }

export default async function MandatesPage({ searchParams }: { searchParams: Promise<{ status?: string }> }) {
  await requireRole('buyer', '/agent/mandates')
  const { status } = await searchParams
  return (
    <div lang="id">
      <MandateList filter={status} />
    </div>
  )
}
