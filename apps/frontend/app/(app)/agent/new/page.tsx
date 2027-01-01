import type { Metadata } from 'next'
import { MandateForm } from '@/components/agent/mandate-form'
import { requireRole } from '@/lib/api/guard'
import { ID } from '@/lib/agent/strings'

export const metadata: Metadata = { title: `${ID.create.title} · Pelagis` }

export default async function NewMandatePage() {
  await requireRole('buyer', '/agent/new')
  return (
    <div lang="id" className="mx-auto flex max-w-[640px] flex-col gap-6">
      <header>
        {/* On a phone the shell shows this title beside the back arrow. */}
        <h1 className="text-h1 text-ink max-lg:sr-only">{ID.create.title}</h1>
        <p className="text-body-sm mt-1 max-w-[56ch] text-ink-muted">{ID.create.intro}</p>
      </header>
      <MandateForm />
    </div>
  )
}
