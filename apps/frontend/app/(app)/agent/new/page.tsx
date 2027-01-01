import type { Metadata } from 'next'
import { MandateForm } from '@/components/agent/mandate-form'
import { PageHead } from '@/components/agent/parts'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.create.title} · Pelagis` }

export default async function NewMandatePage() {
  await requireRole('buyer', '/agent/new')
  return (
    <div lang="id" className="flex flex-col gap-5">
      <h1 className="sr-only">{ID.create.title}</h1>
      <PageHead title={ID.create.title} />
      <MandateForm />
    </div>
  )
}
