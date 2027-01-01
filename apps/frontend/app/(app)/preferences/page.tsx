import { PreferenceForm } from '@/components/buyer/preference-form'
import { requireRole } from '@/lib/api/guard'
import { BUYER } from '@/lib/buyer/strings'
import { loadSavedProfile } from './load'

// Data in, no function props: the form owns its own save and preview, so this
// stays a Server Component. Passing a closure across the boundary breaks prerender.
export default async function PreferencesPage() {
  const me = await requireRole('buyer', '/preferences')
  const { preferences, counts, loadFailed } = await loadSavedProfile(me.id)

  return (
    <div lang="id" className="mx-auto max-w-[640px]">
      <header className="mb-8">
        {/* The shell shows this title in the top bar. */}
        <h1 className="sr-only">{BUYER.profile.title}</h1>
        <p className="text-body-sm max-w-[52ch] text-ink-muted">{BUYER.profile.intro}</p>
      </header>
      <PreferenceForm
        buyerId={me.id}
        initial={preferences}
        initialCounts={counts}
        loadFailed={loadFailed}
      />
    </div>
  )
}
