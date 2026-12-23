'use client'

import { Fragment, useCallback } from 'react'
import { Footprints, ShieldWarning } from '@phosphor-icons/react/dist/ssr'
import { EmptyState } from '@/components/common/empty-state'
import { clockTime, count, lotName, usd, when } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { usePoll } from '@/lib/agent/use-poll'
import { listRuns, type LotName, type Run, type Step } from '@/lib/api/agent'
import { CardsLoading, LoadFailed } from './load-states'

const T = ID.trace
const POLL_MS = 10_000

type Lots = Record<string, LotName>

/** The lot by species, kg and landing point; its id when the API could not name it. */
function lotText(id: string, lots: Lots | undefined): string {
  const lot = lots?.[id]
  return lot ? lotName(lot) : id
}

function triggerText(run: Run): string {
  const event = run.event
  if (!event) return T.manualTrigger
  const label = T.events[event.type] ?? event.type
  const payload = event.payload ?? {}
  if (event.type === 'new_lot' && Array.isArray(payload.lot_ids)) return `${label}: ${T.lotsCount(payload.lot_ids.length)}`
  if (typeof payload.lot_id === 'string') return `${label}: ${T.onLot(lotText(payload.lot_id, run.lots))}`
  return label
}

function outcomeText(run: Run): { text: string; tone: string } {
  if (run.status === 'skipped_by_gate') {
    const check = run.gate?.failed ?? ''
    return { text: T.gateSkipped(T.gateChecks[check] ?? check), tone: 'text-ink-muted' }
  }
  if (run.status === 'running') return { text: T.running, tone: 'text-state-warn' }
  if (run.status === 'failed') return { text: T.failed, tone: 'text-state-error' }
  const action = run.terminal_action ?? ''
  return {
    text: T.terminal[action] ?? action,
    tone: action === 'forced_escalate' ? 'text-state-warn' : 'text-ink',
  }
}

/** One line of JSON with a space at every boundary, so it wraps between items and not inside an id. */
function inlineJson(value: unknown): string {
  return JSON.stringify(value, null, 1).replace(/\n\s*/g, ' ')
}

/**
 * `lot=20 kg tenggiri, PPI Muara Angke · price_per_kg=70000`: the arguments that say
 * what the call was about. A lot the API named is shown by name; the detail keeps the id.
 */
function argsSummary(args: Record<string, unknown> | null | undefined, lots: Lots | undefined): [key: string, value: string][] {
  if (!args) return []
  return Object.entries(args)
    .filter(([key]) => key !== 'reason' && key !== 'message_to_user' && key !== 'wait_reason')
    .slice(0, 3)
    .map(([key, value]): [string, string] => {
      if (key === 'lot_id' && typeof value === 'string' && lots?.[value]) return ['lot', lotText(value, lots)]
      return [key, typeof value === 'object' ? inlineJson(value) : String(value)]
    })
}

function codeText(code: string | null): string {
  if (!code) return ''
  return `${T.codes[code] ?? code} (${code})`
}

function Json({ label, value }: { label: string; value: unknown }) {
  if (value === undefined || value === null) return null
  return (
    <div className="flex flex-col gap-1">
      <p className="text-label text-ink-muted">{label}</p>
      {/* Wraps at spaces; a longer token scrolls sideways instead of breaking. */}
      <pre
        tabIndex={0}
        aria-label={label}
        className="text-num-sm max-h-72 overflow-auto whitespace-pre-wrap rounded-[var(--radius-input)] bg-bg-sunken p-3 text-ink"
      >
        {JSON.stringify(value, null, 2)}
      </pre>
    </div>
  )
}

function StepDetail({ step }: { step: Step }) {
  return (
    <details className="group mt-1">
      <summary className="text-body-sm inline-flex min-h-11 cursor-pointer items-center text-ink-muted underline underline-offset-4 hover:text-ink">
        {T.stepDetail}
      </summary>
      <div className="mt-2 flex flex-col gap-3">
        <Json label={T.args} value={step.args} />
        <Json label={T.result} value={step.result} />
      </div>
    </details>
  )
}

function ScreenerStep({ step }: { step: Step }) {
  const hit = step.screener
  return (
    <div className="flex flex-col gap-2 rounded-[var(--radius-input)] border border-state-error bg-surface p-3">
      <p className="text-body-sm flex items-center gap-2 font-medium text-state-error">
        <ShieldWarning size={18} weight="bold" aria-hidden />
        {T.screenerTitle}
      </p>
      <dl className="text-body-sm grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt className="text-ink-muted">{T.screenerSource}</dt>
        <dd className="text-num-sm break-all text-ink">{hit?.source}</dd>
        <dt className="text-ink-muted">{T.screenerRules}</dt>
        <dd className="text-num-sm break-words text-ink">{hit?.rules.join(', ')}</dd>
      </dl>
      {hit?.excerpt && (
        <blockquote className="text-body-sm rounded-[var(--radius-input)] bg-bg-sunken p-3 text-ink">
          &ldquo;{hit.excerpt}&rdquo;
        </blockquote>
      )}
      <p className="text-body-sm text-ink-muted">{hit?.revoked === false ? T.screenerNoteLeftOut : T.screenerNote}</p>
    </div>
  )
}

type Served = { provider?: string; model?: string; fallback_from?: { provider?: string; reason?: string } }

const providerName = (id?: string) => (id ? (T.providers[id] ?? id) : '')

/** Which provider answered a model call, and why it was not the usual one. */
function ServedBy({ step }: { step: Step }) {
  const attempts = step.result?.attempts as { provider?: string }[] | undefined
  if (step.status === 'error' && attempts?.length) {
    return (
      <p className="text-body-sm text-ink-muted">{T.bothFailed(attempts.map((a) => providerName(a.provider)))}</p>
    )
  }
  const served = step.result?.served_by as Served | undefined
  if (!served?.provider) return null
  const from = served.fallback_from
  return (
    <p className="text-body-sm text-ink-muted">
      {T.servedBy(served.model || providerName(served.provider))}
      {from &&
        ` ${T.fallback(providerName(from.provider), T.fallbackWhy[from.reason ?? ''] ?? T.fallbackWhy.server_error, providerName(served.provider))}`}
    </p>
  )
}

function StepRow({ step, lots }: { step: Step; lots?: Lots }) {
  const time = step.at ? clockTime(step.at) : ''
  const latency = step.latency_ms !== null ? T.latency(count(step.latency_ms)) : ''

  let body
  if (step.kind === 'screener') {
    body = <ScreenerStep step={step} />
  } else if (step.kind === 'model_call') {
    const calls = (step.result?.tool_calls as { name: string }[] | undefined) ?? []
    body = (
      <>
        <p className="text-body-sm text-ink">
          {step.status === 'error' ? `${T.modelCall}: ${T.stepError}` : T.modelCall}
          {calls.length > 0 ? (
            <>
              {', '}
              {T.modelAsks('')}
              <span className="text-num-sm text-ink">{calls.map((c) => c.name).join(', ')}</span>
            </>
          ) : step.status === 'ok' ? (
            `, ${T.modelText}`
          ) : null}
        </p>
        <ServedBy step={step} />
        <StepDetail step={step} />
      </>
    )
  } else {
    const name = step.tool_name ?? ''
    const summary = argsSummary(step.args, lots)
    const args = (step.args ?? {}) as Record<string, unknown>
    const waitReason = name === 'finish_turn' && step.status === 'ok' ? (args.wait_reason as string | undefined) : undefined
    body = (
      <>
        <p className="text-body-sm text-ink">
          {T.tools[name] ?? name} <span className="text-num-sm text-ink-muted">{name}</span>
        </p>
        {summary.length > 0 && (
          <p className="text-num-sm break-words text-ink-muted">
            {summary.map(([key, value], i) => (
              <Fragment key={key}>
                {i > 0 && ' · '}
                {key}=<wbr />
                {value}
              </Fragment>
            ))}
          </p>
        )}
        {step.status !== 'ok' && (
          <p className="text-body-sm text-state-error">
            {step.status === 'rejected' ? T.stepRejected : T.stepError}: {codeText(step.rejection_code)}
          </p>
        )}
        {waitReason && (
          <p className="text-body-sm text-ink">
            {T.waitReason}: {waitReason}
          </p>
        )}
        <StepDetail step={step} />
      </>
    )
  }

  return (
    <li className="grid grid-cols-[2rem_1fr] gap-3">
      <span className="text-num-sm pt-0.5 text-ink-faint">{step.index + 1}</span>
      <div className="min-w-0">
        {body}
        <p className="text-num-sm mt-1 text-ink-faint">
          {time}
          {latency ? ` · ${latency}` : ''}
        </p>
      </div>
    </li>
  )
}

function RunCard({ run }: { run: Run }) {
  const outcome = outcomeText(run)
  const checks = run.gate?.checks ?? []
  const meta = [
    run.model,
    run.input_tokens !== null && run.output_tokens !== null
      ? T.tokens(count(run.input_tokens), count(run.output_tokens))
      : null,
    run.status === 'skipped_by_gate' ? null : run.cost_usd ? T.cost(usd(run.cost_usd)) : T.costUnknown,
    run.latency_ms !== null ? T.runTotal((run.latency_ms / 1000).toLocaleString('id-ID', { maximumFractionDigits: 1 })) : null,
  ].filter(Boolean)

  return (
    <section className="flex flex-col gap-4 rounded-[var(--radius-card)] border border-line bg-surface p-5">
      <header className="flex flex-col gap-1">
        <p className="text-label text-ink-muted">
          {T.trigger} · {run.started_at ? when(run.started_at) : ''}
        </p>
        <h3 className="text-h3 text-ink">{triggerText(run)}</h3>
        <p className={`text-body-sm font-medium ${outcome.tone}`}>{outcome.text}</p>
        {meta.length > 0 && <p className="text-num-sm break-words text-ink-muted">{meta.join(' · ')}</p>}
        {run.error && (
          <p className="text-num-sm break-words text-state-error">
            {T.error}: {run.error}
          </p>
        )}
      </header>

      <details>
        <summary className="text-body-sm inline-flex min-h-11 cursor-pointer items-center text-ink">
          {T.gate}: {run.gate?.passed ? T.gatePassed : T.gateSkipped(T.gateChecks[run.gate?.failed ?? ''] ?? '')}
        </summary>
        <ul className="mt-2 flex flex-col gap-1">
          {checks.map((c) => (
            <li key={c.check} className="text-num-sm flex gap-2">
              <span className={c.ok ? 'text-state-live' : 'text-state-error'}>{c.ok ? T.checkOk : T.checkFailed}</span>
              <span className="text-ink">{c.check}</span>
              {c.detail && <span className="text-ink-muted">{c.detail}</span>}
            </li>
          ))}
        </ul>
      </details>

      {run.steps.length > 0 && (
        <>
          <p className="text-label text-ink-muted">{T.steps(run.steps.length)}</p>
          <ol className="flex flex-col gap-4">
            {run.steps.map((step) => (
              <StepRow key={step.index} step={step} lots={run.lots} />
            ))}
          </ol>
        </>
      )}

      {run.message_to_user && (
        <div className="rounded-[var(--radius-input)] bg-bg-sunken px-3 py-2">
          <p className="text-label text-ink-muted">{T.agentMessage}</p>
          <p className="text-body-sm text-ink">{run.message_to_user}</p>
        </div>
      )}
    </section>
  )
}

/** Jejak Agen (spec section 14): every run of a mandate, newest first. */
export function AgentTrace({ mandateId }: { mandateId: string }) {
  const fetcher = useCallback(() => listRuns(mandateId), [mandateId])
  const { data, error, loading, reload } = usePoll<Run[]>(fetcher, POLL_MS)

  if (loading && !data) return <CardsLoading />
  if (error && !data) return <LoadFailed title={T.loadFailed} reason={error} onRetry={() => void reload()} />
  if (!data || data.length === 0) {
    return (
      <div className="rounded-[var(--radius-card)] border border-line bg-surface">
        <EmptyState icon={Footprints} message={T.empty} />
      </div>
    )
  }
  return (
    <div className="flex flex-col gap-4">
      <p className="text-body-sm max-w-[60ch] text-ink-muted">{T.intro}</p>
      {data.map((run) => (
        <RunCard key={run.id} run={run} />
      ))}
    </div>
  )
}
