import type { Metadata } from 'next'
import { MandateList } from '@/components/agent/mandate-list'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.mandates.listTitle} · Pelagis` }

export default async function MandatesPage() {
  await requireRole('buyer', '/agent/mandates')
  return (
    <div lang="id" className="mx-auto flex max-w-[640px] flex-col gap-6">
      {/* On a phone the shell shows this title beside the back arrow. */}
      <h1 className="text-h1 text-ink max-lg:sr-only">{ID.mandates.listTitle}</h1>
      <MandateList />
    </div>
  )
}
