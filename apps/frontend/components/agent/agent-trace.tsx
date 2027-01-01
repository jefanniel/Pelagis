'use client'

import { Fragment, useCallback } from 'react'
import {
  ChartLine,
  ClipboardText,
  Fish,
  ShieldWarning,
  Star,
  Swap,
  Wrench,
} from '@phosphor-icons/react/dist/ssr'
import type { Icon } from '@phosphor-icons/react'
import { EmptyState } from '@/components/common/empty-state'
import {
  AgentIcon,
  ChevronDownIcon,
  LoadingIcon,
  ModelIcon,
  ProposalIcon,
  ReadLotIcon,
  RejectedIcon,
  SearchLotsIcon,
  TurnDoneIcon,
  WeighingIcon,
} from '@/components/common/icons'
import { clockTime, count, lotName, timeAgo, usd, when } from '@/lib/agent/format'
import { ID } from '@/lib/agent/strings'
import { usePoll } from '@/lib/agent/use-poll'
import { listRuns, type LotName, type Run, type Step } from '@/lib/api/agent'
import { useNow } from '@/components/lot/countdown'
import { CardsLoading, LoadFailed } from './load-states'
import { Fact, Rule, Tag } from './parts'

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

const SUMMARY =
  'text-body-sm flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 text-ink-muted hover:text-ink [&::-webkit-details-marker]:hidden'

function StepDetail({ step }: { step: Step }) {
  return (
    <details className="group mt-1">
      <summary className={SUMMARY}>
        <span className="group-open:hidden">{T.stepDetail}</span>
        <span className="hidden group-open:inline">{T.stepDetailClose}</span>
        <ChevronDownIcon size={14} className="shrink-0 transition-transform group-open:rotate-180" aria-hidden />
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
      </>
    )
  }

  const bad = step.status !== 'ok' || step.kind === 'screener'
  return (
    <li className="relative grid grid-cols-[2rem_minmax(0,1fr)] gap-3 pb-3 last:pb-0">
      {/* The line to the next step. */}
      <span aria-hidden className="absolute bottom-0 left-4 top-9 w-px bg-line-strong [li:last-child>&]:hidden" />
      <span
        aria-hidden
        className={`grid size-8 place-items-center rounded-full border border-line-strong bg-surface-raised ${
          bad ? 'text-state-error' : step.tool_name === 'propose_bid' ? 'text-accent-bright' : 'text-ink'
        }`}
      >
        {stepIcon(step)}
      </span>
      <div className="min-w-0 pt-1">
        {body}
        <p className="text-num-sm text-ink-muted">
          {time}
          {latency ? ` · ${latency}` : ''}
        </p>
        {step.kind !== 'screener' && <StepDetail step={step} />}
      </div>
    </li>
  )
}

const TOOL_ICON: Record<string, Icon> = {
  get_mandate_status: ClipboardText,
  search_lots: SearchLotsIcon,
  get_lot: ReadLotIcon,
  get_bid_history: AgentIcon,
  get_price_stats: ChartLine,
  get_knowledge_card: Fish,
  get_species_reviews: Star,
  propose_bid: ProposalIcon,
  propose_substitute: Swap,
  finish_turn: TurnDoneIcon,
}

function stepIcon(step: Step) {
  const Glyph =
    step.kind === 'screener'
      ? ShieldWarning
      : step.kind === 'model_call'
        ? WeighingIcon
        : step.status === 'rejected'
          ? RejectedIcon
          : (TOOL_ICON[step.tool_name ?? ''] ?? Wrench)
  return <Glyph size={16} weight="fill" />
}

function RunCard({ run, number }: { run: Run; number: number }) {
  const outcome = outcomeText(run)
  const checks = run.gate?.checks ?? []
  const meta = [
    run.input_tokens !== null && run.output_tokens !== null
      ? T.tokens(count(run.input_tokens), count(run.output_tokens))
      : null,
    run.status === 'skipped_by_gate' ? null : run.cost_usd ? T.cost(usd(run.cost_usd)) : T.costUnknown,
    run.latency_ms !== null ? T.runTotal((run.latency_ms / 1000).toLocaleString('id-ID', { maximumFractionDigits: 1 })) : null,
  ].filter(Boolean)

  return (
    <section className="flex min-w-0 flex-col gap-3 rounded-[var(--radius-card)] border border-line bg-bg p-4">
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-body font-medium text-ink">{T.turn(number)}</h3>
          {run.gate && <Tag tone={run.gate.passed ? 'green' : 'orange'}>{run.gate.passed ? T.gateTagOk : T.gateTagFailed}</Tag>}
        </div>
        <dl className="text-body-sm grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1">
          <dt className="text-ink-muted">{T.trigger}</dt>
          <dd className="text-ink">
            <span>{triggerText(run)}</span>
            {run.started_at && <span className="block text-ink-muted">{when(run.started_at)} WIB</span>}
          </dd>
          <dt className="text-ink-muted">{T.outcome}</dt>
          <dd className={`font-medium ${outcome.tone}`}>{outcome.text}</dd>
        </dl>
      </header>

      {run.message_to_user && (
        <div className="rounded-[var(--radius-input)] border border-dashed border-line-strong px-3 py-2.5">
          <p className="text-label text-ink-muted">{T.agentMessage}</p>
          <p className={`text-body-sm mt-0.5 ${run.status === 'failed' ? 'text-state-warn' : 'text-ink'}`}>{run.message_to_user}</p>
        </div>
      )}
      {run.error && (
        <details className="group">
          <summary className={SUMMARY}>
            {T.errorDetail}
            <ChevronDownIcon size={14} className="shrink-0 transition-transform group-open:rotate-180" aria-hidden />
          </summary>
          <p className="text-num-sm break-words text-state-error">
            {T.error}: {run.error}
          </p>
        </details>
      )}

      <Rule />
      <details className="group">
        <summary className={SUMMARY}>
          <span>
            {T.gate}: {run.gate?.passed ? T.gatePassed : T.gateSkipped(T.gateChecks[run.gate?.failed ?? ''] ?? '')}
          </span>
          <ChevronDownIcon size={14} className="shrink-0 transition-transform group-open:rotate-180" aria-hidden />
        </summary>
        <ul className="mt-1 flex flex-col gap-1">
          {checks.map((c) => (
            <li key={c.check} className="text-num-sm flex flex-wrap gap-x-2">
              <span className={c.ok ? 'text-state-live-text' : 'text-state-error'}>{c.ok ? T.checkOk : T.checkFailed}</span>
              <span className="text-ink">{c.check}</span>
              {c.detail && <span className="text-ink-muted">{c.detail}</span>}
            </li>
          ))}
        </ul>
      </details>

      {(run.steps.length > 0 || run.status === 'running') && (
        <>
          <Rule />
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              {run.model && <p className="text-body-sm break-words font-medium text-ink">{run.model}</p>}
              {meta.length > 0 && <p className="text-num-sm break-words text-ink-muted">{meta.join(' · ')}</p>}
            </div>
            <p className="text-label shrink-0 text-ink-muted">{T.steps(run.steps.length)}</p>
          </div>
          <ol className="flex flex-col">
            {run.steps.map((step) => (
              <StepRow key={step.index} step={step} lots={run.lots} />
            ))}
            {run.status === 'running' && (
              <li className="grid grid-cols-[2rem_minmax(0,1fr)] items-center gap-3">
                <LoadingIcon size={20} className="mx-auto animate-spin text-accent-bright" aria-hidden />
                <span className="text-body-sm text-ink-muted">{T.workingNow}</span>
              </li>
            )}
          </ol>
        </>
      )}
    </section>
  )
}

/** When the agent last worked, and what its turns add up to. */
function TraceHead({ runs }: { runs: Run[] }) {
  const now = useNow()
  const last = runs[0]
  const proposals = runs.reduce(
    (sum, run) =>
      sum +
      run.steps.filter((s) => s.status === 'ok' && (s.tool_name === 'propose_bid' || s.tool_name === 'propose_substitute')).length,
    0
  )
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-start gap-3">
        <span className="grid size-11 shrink-0 place-items-center rounded-[var(--radius-input)] border border-line-strong bg-bg text-ink">
          <ModelIcon size={22} aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-body font-medium text-ink">{T.agent}</h2>
          <p className="text-body-sm text-ink-muted">
            {last.started_at && now !== null ? T.lastWorked(timeAgo(now - new Date(last.started_at).getTime())) : ''}
          </p>
        </div>
        {last.status === 'running' && <Tag tone="blue">{T.working}</Tag>}
        {last.status === 'failed' && <Tag tone="orange">{T.interrupted}</Tag>}
      </div>
      <dl className="grid grid-cols-2 gap-4">
        <Fact label={T.turnCount}>{T.turnsValue(count(runs.length))}</Fact>
        <Fact label={T.proposalCount}>{T.proposalsValue(count(proposals))}</Fact>
      </dl>
    </div>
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
      <EmptyState icon={ModelIcon} message={T.empty} />
    )
  }
  return (
    <div className="flex flex-col gap-4">
      <TraceHead runs={data} />
      <Rule />
      <div>
        <h2 className="text-body font-medium text-ink">{T.history}</h2>
        <p className="text-body-sm mt-1 max-w-[60ch] text-ink-muted">{T.intro}</p>
      </div>
      {data.map((run, i) => (
        // Newest first, numbered from the first turn.
        <RunCard key={run.id} run={run} number={data.length - i} />
      ))}
    </div>
  )
}
