'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/common/button'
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
import { ProposalCard } from './proposal-card'
import { PushPrompt } from './push-prompt'

const T = ID.status
const POLL_MS = 10_000

/** Won, leading and awaiting approval, as shares of the target. Text carries the numbers; colour is never alone. */
export function ProgressBar({ m }: { m: Mandate }) {
  const target = Number(m.target_kg) || 1
  const parts = [
    { key: 'won', label: T.won, value: Number(m.progress.kg_won), bar: 'bg-state-live' },
    { key: 'leading', label: T.leading, value: Number(m.progress.kg_leading), bar: 'bg-ink-muted' },
    { key: 'pending', label: T.pendingApproval, value: Number(m.progress.kg_pending), bar: 'bg-line-strong' },
  ]
  // To the 0.1 kg the page shows, so a few grams over never read as "lebih 0 kg".
  const over = Math.round((parts.reduce((sum, p) => sum + p.value, 0) - target) * 10) / 10
  return (
    <div className="flex flex-col gap-3">
      <div
        className="flex h-3 w-full overflow-hidden rounded-full bg-bg-sunken"
        role="img"
        aria-label={parts.map((p) => `${p.label} ${kg(p.value)}`).join(', ')}
      >
        {parts.map((p) => (
          <span key={p.key} className={p.bar} style={{ width: `${Math.min(100, (p.value / target) * 100)}%` }} />
        ))}
      </div>
      <ul className="text-body-sm flex flex-wrap gap-x-5 gap-y-1">
        {parts.map((p) => (
          <li key={p.key} className="flex items-center gap-2">
            <span className={`size-2.5 rounded-full ${p.bar}`} aria-hidden />
            <span className="text-ink-muted">{p.label}</span>
            <span className="text-num-sm text-ink">{kg(p.value)}</span>
          </li>
        ))}
        <li className="flex items-center gap-2">
          <span className="size-2.5 rounded-full border border-line-strong" aria-hidden />
          {over > 0 ? (
            <span className="text-ink">{T.covered(kg(over))}</span>
          ) : (
            <>
              <span className="text-ink-muted">{T.remaining}</span>
              <span className="text-num-sm text-ink">{kg(Math.max(0, Number(m.progress.remaining_kg)))}</span>
            </>
          )}
        </li>
      </ul>
    </div>
  )
}

function History({ mandateId }: { mandateId: string }) {
  const fetcher = useCallback(() => listProposals({ mandateId }), [mandateId])
  const { data } = usePoll<Proposal[]>(fetcher, 30_000)
  const decided = (data ?? [])
    .filter((p) => p.status !== 'pending')
    .sort((a, b) => (b.decided_at ?? '').localeCompare(a.decided_at ?? ''))
    .slice(0, 10)
  return (
    <section className="flex flex-col gap-3" aria-labelledby="history-heading">
      <h2 id="history-heading" className="text-h3 text-ink">
        {ID.queue.historyTitle}
      </h2>
      {decided.length === 0 ? (
        <p className="text-body-sm text-ink-muted">{ID.queue.historyEmpty}</p>
      ) : (
        decided.map((p) => <ProposalCard key={p.id} proposal={p} />)
      )}
    </section>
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

  if (loading && !m) return <CardsLoading count={1} />
  if (error && !m) return <LoadFailed title={T.loadFailed} reason={error} onRetry={refresh} />
  if (!m) return null

  const live = m.status === 'active' || m.status === 'paused'
  const tabs = [
    { key: 'antrean', label: T.tabQueue(m.pending_proposals) },
    { key: 'jejak', label: T.tabTrace },
  ] as const

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href="/agent" className="text-body-sm inline-flex min-h-11 items-center text-ink-muted hover:text-ink">
          {T.back}
        </Link>
        <h1 className="text-h1 text-ink">{ID.mandates.card(kg(m.target_kg), speciesName(m.species_id))}</h1>
        <p className="text-label mt-1 text-ink-muted">{ID.mandates.status[m.status] ?? m.status}</p>
      </div>

      <section aria-label={T.progressLabel} className="flex flex-col gap-5 rounded-[var(--radius-card)] border border-line bg-surface p-5">
        <ProgressBar m={m} />
        <dl className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div>
            <dt className="text-label text-ink-muted">{T.budgetLeft}</dt>
            <dd className="text-num-lg text-ink">{rp(m.progress.budget_remaining)}</dd>
            <dd className="text-body-sm text-ink-muted">{T.budgetOf(rp(m.budget_total))}</dd>
          </div>
          <div>
            <dt className="text-label text-ink-muted">{T.deadline}</dt>
            <dd className="text-body text-ink">{whenWithDay(m.deadline)}</dd>
          </div>
          <div>
            <dt className="text-label text-ink-muted">{T.turnsLeft}</dt>
            <dd className="text-num-lg text-ink">{count(m.progress.turns_left)}</dd>
          </div>
        </dl>

        <div className="rounded-[var(--radius-input)] bg-bg-sunken px-3 py-2">
          <p className="text-label text-ink-muted">{T.lastMessage}</p>
          <p className="text-body-sm text-ink">{m.last_message?.text ?? T.noMessage}</p>
          {m.last_message?.question && (
            <p className="text-body-sm mt-1 text-ink">
              {T.question}: {m.last_message.question}
            </p>
          )}
        </div>

        {live && (
          <div className="flex flex-col gap-2 sm:flex-row">
            {m.status === 'active' ? (
              <Button variant="secondary" size="sm" loading={busy === 'pause'} onClick={() => act('pause')}>
                {T.pause}
              </Button>
            ) : (
              <Button variant="secondary" size="sm" loading={busy === 'resume'} onClick={() => act('resume')}>
                {T.resume}
              </Button>
            )}
            <Button variant="danger" size="sm" onClick={() => setConfirmCancel(true)}>
              {T.cancel}
            </Button>
          </div>
        )}
        <div aria-live="polite">
          {actionError && (
            <p role="alert" className="text-body-sm text-state-error">
              {actionError}
            </p>
          )}
        </div>
      </section>

      {m.status === 'active' && settings && <PushPrompt publicKey={settings.push_public_key} />}
      {settings && ((settings.demo_mode && live) || settings.demo_reset) && (
        <DemoPanel
          mandateId={mandateId}
          onChange={refresh}
          botControls={settings.demo_mode && live}
          reset={settings.demo_reset}
        />
      )}

      <nav aria-label={T.tabsLabel} className="flex gap-1 border-b border-line">
        {tabs.map((t) => (
          <Link
            key={t.key}
            href={`/agent/${encodeURIComponent(mandateId)}?tab=${t.key}`}
            replace
            scroll={false}
            aria-current={tab === t.key ? 'page' : undefined}
            className={[
              'text-body-sm -mb-px flex min-h-11 items-center border-b-2 px-3',
              tab === t.key ? 'border-accent text-ink' : 'border-transparent text-ink-muted hover:text-ink',
            ].join(' ')}
          >
            {t.label}
          </Link>
        ))}
      </nav>

      {tab === 'antrean' ? (
        <div className="flex flex-col gap-8">
          <ApprovalQueue mandateId={mandateId} onChange={refresh} />
          <History mandateId={mandateId} />
        </div>
      ) : (
        <AgentTrace mandateId={mandateId} />
      )}

      <Sheet
        open={confirmCancel}
        onClose={() => setConfirmCancel(false)}
        title={T.cancelTitle}
        variant="modal"
        footer={
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Button variant="secondary" onClick={() => setConfirmCancel(false)}>
              {ID.common.cancel}
            </Button>
            <Button variant="danger" loading={busy === 'cancel'} onClick={() => act('cancel')}>
              {T.cancelConfirm}
            </Button>
          </div>
        }
      >
        <p className="text-body text-ink">{T.cancelBody}</p>
      </Sheet>
    </div>
  )
}
