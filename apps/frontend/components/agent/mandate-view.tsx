'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/common/button'
import { EmptyState } from '@/components/common/empty-state'
import { CancelMandateIcon, NoProposalIcon, PauseIcon, PlayIcon } from '@/components/common/icons'
import { Sheet } from '@/components/common/sheet'
import { count, kg, rp, speciesName, whenWithDay } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { failureText, usePoll } from '@/lib/agent/use-poll'
import {
  getAgentSettings,
  getMandate,
  listProposals,
  mandateAction,
  type AgentSettings,
  type Mandate,
  type Proposal,
} from '@/lib/api/agent'
import { AgentTrace } from './agent-trace'
import { ApprovalQueue } from './approval-queue'
import { DemoPanel } from './demo-panel'
import { CardsLoading, LoadFailed } from './load-states'
import { chipClass, ChipRow, Fact, MandateTag, PageHead, Rule, SpeciesThumb, tabClass } from './parts'
import { ProposalCard } from './proposal-card'
import { PushPrompt } from './push-prompt'

const T = ID.status
const POLL_MS = 10_000

/** Won, leading and awaiting approval, as shares of the target. Text carries the numbers; colour is never alone. */
export function ProgressBar({ m }: { m: Mandate }) {
  const target = Number(m.target_kg) || 1
  const parts = [
    { key: 'won', label: T.won, value: Number(m.progress.kg_won), bar: 'bg-accent' },
    { key: 'leading', label: T.leading, value: Number(m.progress.kg_leading), bar: 'bg-state-live' },
    { key: 'pending', label: T.pendingApproval, value: Number(m.progress.kg_pending), bar: 'bg-state-warn' },
  ]
  // To the 0.1 kg the page shows, so a few grams over never read as "lebih 0 kg".
  const over = Math.round((parts.reduce((sum, p) => sum + p.value, 0) - target) * 10) / 10
  return (
    <div className="flex flex-col gap-4">
      <div
        className="flex h-2.5 w-full overflow-hidden rounded-full bg-line-strong"
        role="img"
        aria-label={parts.map((p) => `${p.label} ${kg(p.value)}`).join(', ')}
      >
        {parts.map((p) => (
          <span key={p.key} className={p.bar} style={{ width: `${Math.min(100, (p.value / target) * 100)}%` }} />
        ))}
      </div>
      <ul className="text-body-sm grid grid-cols-1 gap-x-5 gap-y-2 min-[420px]:grid-cols-2">
        {parts.map((p) => (
          <li key={p.key} className="flex items-center gap-2">
            <span className={`size-2 shrink-0 rotate-45 ${p.bar}`} aria-hidden />
            <span className="text-ink-muted">{p.label}</span>
            <span className="num ml-auto font-medium text-ink">{kg(p.value)}</span>
          </li>
        ))}
        <li className="flex items-center gap-2">
          <span className="size-2 shrink-0 rotate-45 bg-ink-faint" aria-hidden />
          {over > 0 ? (
            <span className="text-ink">{T.covered(kg(over))}</span>
          ) : (
            <>
              <span className="text-ink-muted">{T.remaining}</span>
              <span className="num ml-auto font-medium text-ink">{kg(Math.max(0, Number(m.progress.remaining_kg)))}</span>
            </>
          )}
        </li>
      </ul>
    </div>
  )
}

const GROUPS = [
  { key: 'pending', statuses: ['pending'] },
  { key: 'placed', statuses: ['placed'] },
  { key: 'failed', statuses: ['failed_recheck'] },
  // Skipped by the buyer or run out of time; the card's tag says which.
  { key: 'skipped', statuses: ['rejected_by_user', 'expired'] },
] as const

const Q = ID.queue

/** The mandate's proposals by outcome. The waiting ones are the approval queue itself. */
function Proposals({ mandateId, onChange }: { mandateId: string; onChange: () => void }) {
  const fetcher = useCallback(() => listProposals({ mandateId }), [mandateId])
  const { data, error, loading, reload } = usePoll<Proposal[]>(fetcher, 15_000)
  const [open, setOpen] = useState<(typeof GROUPS)[number]['key']>('pending')
  const pick = (statuses: readonly string[]) => (data ?? []).filter((p) => statuses.includes(p.status))
  const shown = pick(GROUPS.find((g) => g.key === open)!.statuses).sort((a, b) =>
    (b.decided_at ?? '').localeCompare(a.decided_at ?? '')
  )
  const changed = useCallback(() => {
    void reload()
    onChange()
  }, [reload, onChange])

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <ChipRow label={Q.groupsLabel} active={open}>
        {GROUPS.map((g) => (
          <button key={g.key} type="button" aria-pressed={open === g.key} onClick={() => setOpen(g.key)} className={chipClass(open === g.key)}>
            {data ? `${Q.groups[g.key]} (${pick(g.statuses).length})` : Q.groups[g.key]}
          </button>
        ))}
      </ChipRow>
      {open === 'pending' ? (
        <ApprovalQueue mandateId={mandateId} onChange={changed} />
      ) : loading && !data ? (
        <CardsLoading />
      ) : error && !data ? (
        <LoadFailed title={Q.loadFailed} reason={error} onRetry={() => void reload()} />
      ) : shown.length === 0 ? (
        <EmptyState icon={NoProposalIcon} message={Q.groupEmpty[open]} />
      ) : (
        shown.map((p) => <ProposalCard key={p.id} proposal={p} />)
      )}
    </div>
  )
}

function DetailLoading() {
  return (
    <div className="flex flex-col gap-5">
      <PageHead title={T.title} back="/agent/mandates" backLabel={T.back} />
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-2">
        <CardsLoading count={1} />
        <div className="hidden lg:block">
          <CardsLoading count={2} />
        </div>
      </div>
    </div>
  )
}

export interface MandateViewProps {
  mandateId: string
  tab: 'antrean' | 'jejak'
}

export function MandateView({ mandateId, tab }: MandateViewProps) {
  const fetcher = useCallback(() => getMandate(mandateId), [mandateId])
  const { data: m, error, loading, reload } = usePoll<Mandate>(fetcher, POLL_MS)
  const [settings, setSettings] = useState<AgentSettings | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [confirmCancel, setConfirmCancel] = useState(false)

  useEffect(() => {
    let alive = true
    getAgentSettings().then(
      (s) => alive && setSettings(s),
      () => alive && setSettings({ demo_mode: false, demo_reset: false, push_public_key: null })
    )
    return () => {
      alive = false
    }
  }, [])

  const refresh = useCallback(() => void reload(), [reload])

  async function act(action: 'pause' | 'resume' | 'cancel') {
    setBusy(action)
    setActionError(null)
    try {
      await mandateAction(mandateId, action)
      setConfirmCancel(false)
      await reload()
    } catch (cause) {
      setActionError(`${T.actionFailed} ${failureText(cause)}`)
    } finally {
      setBusy(null)
    }
  }

  if (loading && !m) return <DetailLoading />
  if (error && !m) {
    return (
      <div className="flex flex-col gap-5">
        <PageHead title={T.title} back="/agent/mandates" backLabel={T.back} />
        <LoadFailed title={T.loadFailed} reason={error} onRetry={refresh} />
      </div>
    )
  }
  if (!m) return null

  const live = m.status === 'active' || m.status === 'paused'
  const tabs = [
    { key: 'antrean', label: T.tabQueue(m.pending_proposals) },
    { key: 'jejak', label: T.tabTrace },
  ] as const

  const cancelButton = (className: string) => (
    <Button
      variant="danger"
      size="sm"
      onClick={() => setConfirmCancel(true)}
      className={className}
      icon={<CancelMandateIcon size={18} aria-hidden />}
    >
      {T.cancel}
    </Button>
  )
  const demo = settings && ((settings.demo_mode && live) || settings.demo_reset)

  return (
    <div className="flex flex-col gap-5">
      <PageHead title={T.title} back="/agent/mandates" backLabel={T.back}>
        {live && cancelButton('')}
      </PageHead>

      {/* On a phone the queue comes before the notification prompt and the demo panel; on a desktop those sit under the mandate. */}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:grid-rows-[auto_auto_1fr] xl:grid-cols-[minmax(0,7fr)_minmax(0,6fr)]">
        <section
          aria-label={T.progressLabel}
          className="flex flex-col gap-4 rounded-[var(--radius-card)] border border-line bg-surface p-4 sm:p-5"
        >
          <div className="flex items-start gap-3">
            <SpeciesThumb speciesId={m.species_id} />
            <div className="min-w-0 flex-1">
              <h1 className="text-h3 text-ink">{ID.mandates.card(kg(m.target_kg), speciesName(m.species_id))}</h1>
              <p className="text-body-sm text-ink-muted">{ID.mandates.deadline(whenWithDay(m.deadline))}</p>
            </div>
            <MandateTag status={m.status} />
          </div>
          <Rule />
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <Fact label={ID.create.maxPrice}>{rp(m.max_price_per_kg)}</Fact>
            <Fact label={T.budgetLeft} note={T.budgetOf(rp(m.budget_total))}>
              {rp(m.progress.budget_remaining)}
            </Fact>
            <Fact label={T.turnsLeft}>{count(m.progress.turns_left)}</Fact>
          </dl>
          <div className="rounded-[var(--radius-input)] border border-line bg-bg p-4">
            <ProgressBar m={m} />
          </div>

          {m.status === 'paused' && <p className="text-body-sm text-state-warn">{T.pausedNote}</p>}

          <div className="rounded-[var(--radius-input)] border border-dashed border-line-strong bg-bg px-3 py-2.5">
            <p className="text-label text-ink-muted">{T.lastMessage}</p>
            <p className="text-body-sm mt-0.5 text-ink">{m.last_message?.text ?? T.noMessage}</p>
            {m.last_message?.question && (
              <p className="text-body-sm mt-1 text-ink">
                {T.question}: {m.last_message.question}
              </p>
            )}
          </div>

          {live && (
            <div className="flex flex-col gap-2">
              {m.status === 'active' ? (
                <Button variant="outline" block loading={busy === 'pause'} onClick={() => act('pause')} icon={<PauseIcon size={16} aria-hidden />}>
                  {T.pause}
                </Button>
              ) : (
                <Button variant="white" block loading={busy === 'resume'} onClick={() => act('resume')} icon={<PlayIcon size={16} aria-hidden />}>
                  {T.resume}
                </Button>
              )}
              {cancelButton('w-full lg:hidden')}
            </div>
          )}
          <div aria-live="polite" className="empty:-mt-4">
            {actionError && (
              <p role="alert" className="text-body-sm text-state-error">
                {actionError}
              </p>
            )}
          </div>
        </section>

        <section
          aria-label={T.tabsLabel}
          className="flex min-w-0 flex-col gap-4 rounded-[var(--radius-card)] border border-line bg-surface-raised p-3 sm:p-4 lg:row-span-3"
        >
          <nav aria-label={T.tabsLabel} className="flex">
            {tabs.map((t) => (
              <Link
                key={t.key}
                href={`/agent/${encodeURIComponent(mandateId)}?tab=${t.key}`}
                replace
                scroll={false}
                aria-current={tab === t.key ? 'page' : undefined}
                className={tabClass(tab === t.key)}
              >
                {t.label}
              </Link>
            ))}
          </nav>
          {tab === 'antrean' ? (
            <Proposals mandateId={mandateId} onChange={refresh} />
          ) : (
            <AgentTrace mandateId={mandateId} />
          )}
        </section>

        {m.status === 'active' && settings && <PushPrompt publicKey={settings.push_public_key} />}

        {demo && (
          <DemoPanel
            mandateId={mandateId}
            onChange={refresh}
            botControls={settings.demo_mode && live}
            reset={settings.demo_reset}
          />
        )}
      </div>

      <Sheet
        open={confirmCancel}
        onClose={() => setConfirmCancel(false)}
        title={T.cancelTitle}
        variant="modal"
        closeLabel={ID.common.close}
        footer={
          <div className="flex flex-col gap-2">
            <Button variant="secondary" block onClick={() => setConfirmCancel(false)}>
              {T.cancelKeep}
            </Button>
            <Button variant="danger-fill" block loading={busy === 'cancel'} onClick={() => act('cancel')}>
              {T.cancelConfirm}
            </Button>
          </div>
        }
      >
        <p className="text-body max-w-[22rem] text-ink">{T.cancelBody}</p>
      </Sheet>
    </div>
  )
}
