/**
 * Indonesian text for the codes in Jejak Agen. A code without a label gets a
 * general sentence, never the code itself: "Buka detail langkah" still has it.
 * evals/tests/unit/test_agent_labels.py fails when the agent has a code that
 * strings.ts does not name.
 */

import type { GateCheck } from '@/lib/api/agent'
import { count, kg, rp, when } from './format'
import { ID } from './strings'

const T = ID.trace

/** A label by its own key only, so a code such as "constructor" finds nothing. */
const label = (labels: Record<string, string>, code: string | null | undefined, unknown: string) =>
  code && Object.hasOwn(labels, code) ? labels[code] : unknown

export const codeText = (code: string | null | undefined) => label(T.codes, code, T.codeUnknown)
export const gateFailureText = (check: string | null | undefined) => label(T.gateChecks, check, T.gateUnknown)
export const checkText = (check: string) => label(T.checks, check, T.checkUnknown)
export const ruleText = (rule: string) => label(T.rules, rule, T.ruleUnknown)

/** The number in a passed check's English detail (agent/gate.py), or nothing when it has another form. */
export function checkDetail({ check, ok, detail = '' }: GateCheck): string {
  if (!ok) return ''
  const number = /(-?\d+(?:\.\d+)?)/.exec(detail)?.[1]
  switch (check) {
    case 'deadline': {
      const at = detail.replace(/^deadline /, '')
      return Number.isNaN(Date.parse(at)) ? '' : `${when(at)} WIB`
    }
    case 'remaining_kg':
      return number ? T.left(kg(number)) : ''
    case 'budget_remaining':
      return number ? T.left(rp(number)) : ''
    case 'max_turns': {
      const turns = /^turns_left (\d+) of (\d+)$/.exec(detail)
      return turns ? T.turnsLeftOf(turns[1], turns[2]) : ''
    }
    case 'event_age':
      return number ? T.seconds(count(Number(number))) : ''
    default:
      return ''
  }
}

/** Where a held-back text came from: `review:1:comment`, `lot:<id>:card.taste`, `card:<species>:limitations[0]`. */
export function sourceText(source: string | null | undefined): string {
  if (!source) return T.sources.unknown
  if (/^review:\d+:comment$/.test(source)) return T.sources.reviewComment
  if (/^review:\d+:actual_use$/.test(source)) return T.sources.reviewUse
  if (/^lot:.+:seller_fisher_group$/.test(source)) return T.sources.fisherGroup
  if (/^card:|^lot:.+:card\./.test(source)) return T.sources.card
  return T.sources.unknown
}
