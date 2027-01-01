/**
 * The buyer agent API (apps/main_api/api/agent.py). Every call runs in the
 * browser with the session cookie; the agent pages fetch on the client so they
 * can poll while the worker adds proposals and runs.
 *
 * Money and kilograms arrive as decimal strings and stay strings until they
 * are formatted, so no float rounding touches a rupiah amount.
 */

import { apiFetch } from './client'

export type ProposalStatus = 'pending' | 'placed' | 'rejected_by_user' | 'failed_recheck' | 'expired'

export interface Benchmark {
  source: 'pelagis_winning_prices' | 'lot_prices'
  insufficient_data?: boolean
  n: number
  days?: number
  median_per_kg?: string
  p25_per_kg?: string
  p75_per_kg?: string
  starting_price_per_kg?: string
  highest_per_kg?: string | null
}

export interface ProposalLot {
  id: string
  species_id: string
  status: string
  landing_point: string | null
  highest_per_kg: string | null
  i_am_leading: boolean
  auction_ends_at: string
  minutes_left: number
  published_at: string
  landed_at: string | null
}

export interface Proposal {
  id: string
  kind: 'bid' | 'substitute'
  mandate_id: string
  status: ProposalStatus
  reason: string
  failure: { code: string; message: string | null } | null
  expires_at: string | null
  created_at: string | null
  decided_at: string | null
  // bid
  price_per_kg?: string
  quantity_kg?: string
  total?: string
  benchmark?: Benchmark | null
  lot?: ProposalLot | null
  // substitute
  substitute_species_id?: string
  verified?: boolean
}

export interface Decision {
  result: 'placed' | 'failed_recheck' | 'rejected'
  failure_code: string | null
  message: string | null
  proposal: Proposal
}

export interface BatchResult {
  results: ({ proposal_id: string } & (Decision | { result: 'not_found' } | { result: 'not_pending'; status: string }))[]
  placed: number
  failed: number
}

export interface Progress {
  kg_won: string
  kg_leading: string
  kg_pending: string
  committed: string
  budget_remaining: string
  remaining_kg: string
  deadline: string
  turns_left: number
}

export interface Mandate {
  id: string
  status: 'draft' | 'active' | 'paused' | 'completed' | 'expired' | 'cancelled'
  species_id: string
  substitute_species_ids: string[]
  target_kg: string
  max_price_per_kg: string
  budget_total: string
  deadline: string
  allow_substitutes: boolean
  max_turns: number
  approved_at: string | null
  created_at: string | null
  progress: Progress
  pending_proposals: number
  instruction_text?: string | null
  last_message?: {
    run_id: string
    terminal_action: string | null
    text: string
    question: string | null
    at: string | null
  } | null
}

export interface DraftFields {
  species_id: string | null
  target_kg: string | null
  max_price_per_kg: string | null
  budget_total: string | null
  deadline: string | null
  allow_substitutes: boolean
}

export interface Draft {
  fields: DraftFields
  missing: (keyof DraftFields)[]
  warnings: string[]
}

export interface MandateInput {
  species_id: string
  target_kg: string
  max_price_per_kg: string
  budget_total: string
  deadline: string
  allow_substitutes: boolean
  instruction_text?: string | null
}

export interface GateCheck {
  check: string
  ok: boolean
  detail?: string
}

export interface Step {
  index: number
  kind: 'model_call' | 'tool_call' | 'screener'
  tool_name: string | null
  status: 'ok' | 'rejected' | 'error'
  rejection_code: string | null
  latency_ms: number | null
  at: string | null
  args?: Record<string, unknown> | null
  result?: Record<string, unknown> | null
  screener?: {
    source: string | null
    rules: string[]
    excerpt: string | null
    action: string | null
    /** False for a flagged review left out of the result: proposals stayed on. */
    revoked: boolean
  }
}

export interface Run {
  id: string
  event_id: string | null
  event: { type: string; payload: Record<string, unknown>; at: string | null } | null
  status: 'skipped_by_gate' | 'running' | 'completed' | 'failed'
  gate: { passed: boolean; failed?: string; checks?: GateCheck[] } | null
  terminal_action: string | null
  message_to_user: string | null
  model: string | null
  input_tokens: number | null
  output_tokens: number | null
  cost_usd: string | null
  latency_ms: number | null
  /** Why the run stopped early. The raw error is only in the server log, under the run's id. */
  failure: 'timeout' | 'provider' | 'internal' | null
  started_at: string | null
  finished_at: string | null
  screener_flagged: boolean
  steps: Step[]
  /** The lots the run mentions, to name them instead of showing ids. */
  lots?: Record<string, LotName>
}

export interface LotName {
  species_id: string
  quantity_kg: string
  landing_point: string | null
}

export interface AgentSettings {
  demo_mode: boolean
  /** The deployment has demo data (PELAGIS_DEMO_DATA) and can be reset to it. */
  demo_reset: boolean
  push_public_key: string | null
}

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
})

export function listProposals(query: { status?: ProposalStatus; mandateId?: string } = {}) {
  const params = new URLSearchParams()
  if (query.status) params.set('status', query.status)
  if (query.mandateId) params.set('mandate_id', query.mandateId)
  const suffix = params.size ? `?${params}` : ''
  return apiFetch<Proposal[]>(`/api/v1/bid-proposals${suffix}`)
}

export function approveProposal(id: string) {
  return apiFetch<Decision>(`/api/v1/bid-proposals/${encodeURIComponent(id)}/approve`, { method: 'POST' })
}

export function rejectProposal(id: string) {
  return apiFetch<Decision>(`/api/v1/bid-proposals/${encodeURIComponent(id)}/reject`, { method: 'POST' })
}

export function approveBatch(ids: string[]) {
  return apiFetch<BatchResult>('/api/v1/bid-proposals/approve-batch', json({ proposal_ids: ids }))
}

export function listMandates() {
  return apiFetch<Mandate[]>('/api/v1/mandates')
}

export function getMandate(id: string) {
  return apiFetch<Mandate>(`/api/v1/mandates/${encodeURIComponent(id)}`)
}

/** One model call on the server; stores nothing. 503 when no model is available. */
export function draftMandate(instruction: string) {
  return apiFetch<Draft>('/api/v1/mandates/draft', { ...json({ instruction }), timeoutMs: 60_000 })
}

export function createMandate(input: MandateInput) {
  return apiFetch<Mandate>('/api/v1/mandates', json(input))
}

export function mandateAction(id: string, action: 'approve' | 'pause' | 'resume' | 'cancel') {
  return apiFetch<Mandate>(`/api/v1/mandates/${encodeURIComponent(id)}/${action}`, { method: 'POST' })
}

export function listRuns(mandateId: string) {
  return apiFetch<Run[]>(`/api/v1/mandates/${encodeURIComponent(mandateId)}/runs`)
}

export function getAgentSettings() {
  return apiFetch<AgentSettings>('/api/v1/agent/settings')
}

export function savePushSubscription(subscription: PushSubscriptionJSON) {
  return apiFetch<void>('/api/v1/push-subscriptions', json({ endpoint: subscription.endpoint, keys: subscription.keys }))
}

export function deletePushSubscription(endpoint: string) {
  return apiFetch<void>('/api/v1/push-subscriptions', { ...json({ endpoint }), method: 'DELETE' })
}

export function demoReset() {
  return apiFetch<{ lots: number }>('/api/v1/demo/reset', { method: 'POST' })
}

export function demoOutbid(lotId: string) {
  return apiFetch<{ lot_id: string; bot: string; amount_per_kg: string }>(
    `/api/v1/demo/outbid/${encodeURIComponent(lotId)}`,
    { method: 'POST' }
  )
}
