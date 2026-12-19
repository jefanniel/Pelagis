import type { Metadata } from 'next'
import { MandateView } from '@/components/agent/mandate-view'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.mandates.title} · Pelagis` }

export default async function MandatePage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>
  searchParams: Promise<{ tab?: string }>
}) {
  const { id } = await params
  const { tab } = await searchParams
  await requireRole('buyer', `/agent/${encodeURIComponent(id)}`)
  return (
    <div lang="id" className="mx-auto max-w-[720px]">
      <MandateView mandateId={id} tab={tab === 'jejak' ? 'jejak' : 'antrean'} />
    </div>
  )
}
