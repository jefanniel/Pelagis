'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { Button } from '@/components/common/button'
import { Field } from '@/components/common/field'
import { Select } from '@/components/common/select'
import { isoToWibInput, kg, rp, speciesName, speciesTitle, whenWithDay, wibInputToIso } from '@/lib/agent/format'
import { parseKilos, parseRupiah } from '@/lib/agent/numbers'
import { ID } from '@/lib/agent/strings'
import { failureText } from '@/lib/agent/use-poll'
import { createMandate, draftMandate, getMandate, mandateAction, type Draft } from '@/lib/api/agent'
import { ApiError } from '@/lib/api/errors'
import { Rule, tabClass } from './parts'
import { SUPPORTED_LABELS } from '@/lib/species'

const T = ID.create

type FieldName = 'species_id' | 'target_kg' | 'max_price_per_kg' | 'budget_total' | 'deadline'
type Values = Record<FieldName, string> & { allow_substitutes: boolean }

const EMPTY: Values = {
  species_id: '', target_kg: '', max_price_per_kg: '', budget_total: '', deadline: '', allow_substitutes: false,
}

const SPECIES_OPTIONS = [
  { value: '', label: T.speciesPlaceholder },
  ...SUPPORTED_LABELS.map((label) => ({ value: `species_${label}`, label: speciesTitle(`species_${label}`) })),
]

function validate(v: Values, now: number): Partial<Record<FieldName, string>> {
  const errors: Partial<Record<FieldName, string>> = {}
  for (const name of ['species_id', 'target_kg', 'max_price_per_kg', 'budget_total', 'deadline'] as FieldName[]) {
    if (!v[name]) errors[name] = T.errors.required
  }
  const numbers: [FieldName, (text: string) => string | null][] = [
    ['target_kg', parseKilos],
    ['max_price_per_kg', parseRupiah],
    ['budget_total', parseRupiah],
  ]
  for (const [name, parse] of numbers) {
    if (!v[name]) continue
    const parsed = parse(v[name])
    if (parsed === null) errors[name] = T.errors.format
    else if (!(Number(parsed) > 0)) errors[name] = T.errors.positive
  }
  if (v.deadline && new Date(wibInputToIso(v.deadline)).getTime() <= now) errors.deadline = T.errors.future
  return errors
}

function fromDraft(draft: Draft): Values {
  const f = draft.fields
  return {
    species_id: f.species_id ?? '',
    target_kg: f.target_kg ? String(Number(f.target_kg)) : '',
    max_price_per_kg: f.max_price_per_kg ? String(Math.round(Number(f.max_price_per_kg))) : '',
    budget_total: f.budget_total ? String(Math.round(Number(f.budget_total))) : '',
    deadline: f.deadline ? isoToWibInput(f.deadline) : '',
    allow_substitutes: f.allow_substitutes,
  }
}

/** What the full target would cost at the price limit, when that is more than the budget. */
function shortfall(v: Values): { short: number; full: number } | null {
  const full = Number(parseKilos(v.target_kg) ?? 0) * Number(parseRupiah(v.max_price_per_kg) ?? 0)
  const budget = Number(parseRupiah(v.budget_total) ?? 0)
  return budget > 0 && full > budget ? { short: full - budget, full } : null
}

/** The API sends its own line about a low budget. The form shows a live one with the numbers, so this one is dropped. */
const BUDGET_WARNING = 'Anggaran lebih kecil'

/**
 * Create a mandate: free text and a form the buyer checks and edits, or the form alone.
 * The draft fills only what the buyer wrote; a field it could not read is
 * marked, never guessed. Approving saves the mandate and starts the agent.
 */
export function MandateForm() {
  const router = useRouter()
  const [instruction, setInstruction] = useState('')
  const [drafting, setDrafting] = useState(false)
  const [draftNote, setDraftNote] = useState<string | null>(null)
  const [warnings, setWarnings] = useState<string[]>([])
  const [missing, setMissing] = useState<FieldName[]>([])
  const [tab, setTab] = useState<'write' | 'form'>('write')
  const [values, setValues] = useState<Values>(EMPTY)
  const [errors, setErrors] = useState<Partial<Record<FieldName, string>>>({})
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  // Saved but not yet approved (approval failed): a retry approves this one
  // instead of saving a second draft.
  const [savedId, setSavedId] = useState<string | null>(null)

  async function makeDraft() {
    setDrafting(true)
    setDraftNote(null)
    try {
      const draft = await draftMandate(instruction)
      setValues(fromDraft(draft))
      setSavedId(null) // new limits: the next approval saves these, never an older saved draft
      setMissing(draft.missing as FieldName[])
      setWarnings(draft.warnings)
      setErrors({})
    } catch (cause) {
      setDraftNote(
        cause instanceof ApiError && cause.status === 503
          ? T.draftUnavailable
          : cause instanceof ApiError && cause.status === 429
            ? T.draftBusy
            : failureText(cause)
      )
    } finally {
      setDrafting(false)
    }
  }

  function set<K extends keyof Values>(name: K, value: Values[K]) {
    setValues((v) => ({ ...v, [name]: value }))
    setSavedId(null) // edited after a save: the next attempt saves these values
    if (name in errors) setErrors((e) => ({ ...e, [name]: undefined }))
  }

  async function approve(event: React.FormEvent) {
    event.preventDefault()
    const found = validate(values, Date.now())
    setErrors(found)
    if (Object.values(found).some(Boolean)) return
    setSaving(true)
    setSaveError(null)
    try {
      let id = savedId
      if (id === null) {
        const mandate = await createMandate({
          species_id: values.species_id,
          // validate() passed, so every number parses.
          target_kg: parseKilos(values.target_kg)!,
          max_price_per_kg: parseRupiah(values.max_price_per_kg)!,
          budget_total: parseRupiah(values.budget_total)!,
          deadline: wibInputToIso(values.deadline),
          allow_substitutes: values.allow_substitutes,
          instruction_text: instruction.trim() || null,
        })
        id = mandate.id
        setSavedId(id)
      }
      try {
        await mandateAction(id, 'approve')
      } catch (cause) {
        // A 409 on a retry usually means the first approval went through and
        // only its reply was lost. Open the mandate instead of letting the
        // buyer resubmit and end up with two active ones.
        if (!(cause instanceof ApiError && cause.status === 409)) throw cause
        const saved = await getMandate(id)
        if (saved.status !== 'active') throw cause
      }
      router.push(`/agent/${encodeURIComponent(id)}`)
    } catch (cause) {
      setSaveError(cause instanceof ApiError && cause.status === 422 ? T.errors.saveFailed : failureText(cause))
      setSaving(false)
    }
  }

  const complete = Object.keys(validate(values, 0)).length === 0
  const summary = complete
    ? T.summary(
        rp(parseRupiah(values.max_price_per_kg)!),
        rp(parseRupiah(values.budget_total)!),
        kg(parseKilos(values.target_kg)!),
        speciesName(values.species_id),
        whenWithDay(wibInputToIso(values.deadline))
      )
    : T.summaryIncomplete
  const hint = (name: FieldName) => (missing.includes(name) && !values[name] ? T.missing : undefined)

  const low = shortfall(values)
  const otherWarnings = warnings.filter((w) => !w.startsWith(BUDGET_WARNING))

  const tabs = [
    { key: 'write', label: T.write },
    { key: 'form', label: T.manual },
  ] as const

  const switcher = (
    <div role="group" aria-label={T.tabsLabel} className="flex">
      {tabs.map((t) => (
        <button key={t.key} type="button" aria-pressed={tab === t.key} onClick={() => setTab(t.key)} className={tabClass(tab === t.key)}>
          {t.label}
        </button>
      ))}
    </div>
  )

  return (
    <div className={tab === 'write' ? 'grid items-start gap-6 lg:grid-cols-[3fr_2fr]' : 'flex flex-col gap-6'}>
      <section className="flex flex-col gap-5">
        {switcher}
        {tab === 'write' && (
          <>
            <p className="text-body-sm max-w-[64ch] text-ink-muted">{T.intro}</p>
            <Field
              label={T.instructionLabel}
              helper={T.instructionHelper}
              multiline
              rows={5}
              maxLength={1000}
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
            />
            <Button
              variant="outline"
              onClick={makeDraft}
              loading={drafting}
              loadingLabel={T.drafting}
              disabled={instruction.trim().length < 3}
              block
              className="sm:w-auto sm:self-start"
            >
              {T.draft}
            </Button>
            <div aria-live="polite" className="empty:-mt-4">
              {drafting && <p className="text-body-sm text-ink-muted">{T.drafting}</p>}
              {draftNote && <p className="text-body-sm text-state-warn">{draftNote}</p>}
            </div>
          </>
        )}
      </section>

      <form
        onSubmit={approve}
        noValidate
        aria-label={T.formTitle}
        className={tab === 'write' ? 'rounded-[var(--radius-card)] border border-line bg-surface p-4 sm:p-5' : ''}
      >
        {/* Locked while a draft is being made: the draft would overwrite anything typed meanwhile. */}
        <fieldset
          disabled={drafting || saving}
          className={`min-w-0 disabled:opacity-60 ${
            tab === 'form' ? 'grid items-start gap-6 lg:grid-cols-[3fr_2fr]' : 'flex flex-col gap-4'
          }`}
        >
          <div className="flex min-w-0 flex-col gap-4">
            {tab === 'write' && <p className="text-body-sm text-ink">{T.formFills}</p>}
            {otherWarnings.length > 0 && (
              <ul className="flex flex-col gap-1">
                {otherWarnings.map((w) => (
                  <li key={w} className="text-body-sm text-state-warn">
                    {w}
                  </li>
                ))}
              </ul>
            )}
            <Select
              label={T.species}
              options={SPECIES_OPTIONS}
              value={values.species_id}
              onChange={(e) => set('species_id', e.target.value)}
              error={errors.species_id}
              helper={hint('species_id')}
            />
            <div className={`grid gap-4 ${tab === 'form' ? 'sm:grid-cols-2' : 'sm:max-lg:grid-cols-2'}`}>
              <Field
                label={T.targetKg}
                inputMode="decimal"
                suffix="kg"
                value={values.target_kg}
                onChange={(e) => set('target_kg', e.target.value)}
                error={errors.target_kg}
                helper={hint('target_kg')}
              />
              <Field
                label={T.maxPrice}
                inputMode="numeric"
                prefix="Rp"
                suffix="/kg"
                value={values.max_price_per_kg}
                onChange={(e) => set('max_price_per_kg', e.target.value)}
                error={errors.max_price_per_kg}
                helper={hint('max_price_per_kg')}
              />
            </div>
            <Field
              label={T.budget}
              inputMode="numeric"
              prefix="Rp"
              value={values.budget_total}
              onChange={(e) => set('budget_total', e.target.value)}
              error={errors.budget_total}
              helper={hint('budget_total') ?? T.budgetHelper}
            />
            <div aria-live="polite" className="not-empty:-mt-2 empty:-mt-4">
              {low && <p className="text-body-sm text-state-warn">{T.overBudget(rp(low.short), rp(low.full))}</p>}
            </div>
            <Field
              label={T.deadline}
              type="datetime-local"
              value={values.deadline}
              onChange={(e) => set('deadline', e.target.value)}
              error={errors.deadline}
              helper={hint('deadline')}
            />
            <label className="flex min-h-11 cursor-pointer items-start gap-3">
              <input
                type="checkbox"
                className="mt-1 size-5 cursor-pointer accent-[var(--color-accent)]"
                checked={values.allow_substitutes}
                onChange={(e) => set('allow_substitutes', e.target.checked)}
              />
              <span className="flex flex-col">
                <span className="text-body-sm text-ink">{T.substitutes}</span>
                <span className="text-body-sm text-ink-muted">{T.substitutesHelper}</span>
              </span>
            </label>
          </div>
          <div
            className={`flex min-w-0 flex-col gap-4 ${
              tab === 'form' ? 'rounded-[var(--radius-card)] border border-line bg-surface p-4 sm:p-5' : ''
            }`}
          >
            <p className="text-body rounded-[var(--radius-input)] bg-bg-sunken p-4 text-ink" aria-live="polite">
              {summary}
            </p>
            <Rule />
            <p className="text-body-sm text-ink-muted">{T.approveHelp}</p>
            <Button type="submit" loading={saving} block>
              {T.approve}
            </Button>
            <div aria-live="polite" className="empty:-mt-4">
              {saveError && (
                <p role="alert" className="text-body-sm text-state-error">
                  {saveError}
                </p>
              )}
            </div>
          </div>
        </fieldset>
      </form>
    </div>
  )
}
