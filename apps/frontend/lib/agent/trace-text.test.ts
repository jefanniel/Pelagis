import { describe, expect, it } from 'vitest'
import { ID } from './strings'
import { checkDetail, checkText, codeText, gateFailureText, ruleText, sourceText } from './trace-text'

const T = ID.trace

describe('codes in Jejak Agen', () => {
  it('names a known code, without the code', () => {
    expect(codeText('PRICE_ABOVE_CAP')).toBe('harga di atas batas mandat')
    expect(codeText('MANDATE_NOT_ACTIVE')).toBe('mandat sudah tidak aktif')
  })

  it.each(['SOMETHING_NEW', 'constructor', '', null])('never shows the unknown code %s', (code) => {
    expect(codeText(code)).toBe(T.codeUnknown)
    expect(gateFailureText(code)).toBe(T.gateUnknown)
    expect(checkText(code ?? '')).toBe(T.checkUnknown)
    expect(ruleText(code ?? '')).toBe(T.ruleUnknown)
  })

  it.each([
    ['remaining_kg', 'remaining_kg 25.000', 'sisa 25 kg'],
    ['budget_remaining', 'budget_remaining 505000.00', 'sisa Rp505.000'],
    ['max_turns', 'turns_left 18 of 20', 'sisa 18 dari 20'],
    ['event_age', 'event age 12s, delayed', '12 detik'],
    ['deadline', 'deadline 2027-01-04T05:41:00+00:00', '4 Jan, 12.41 WIB'],
    ['kill_switch', 'PELAGIS_AGENT_ENABLED is off', ''],
    ['single_run', 'reaped 1 stale run(s)', ''],
    ['deadline', 'deadline unknown', ''],
  ])('shows the number of the %s check', (check, detail, shown) => {
    expect(checkDetail({ check, ok: true, detail }).replace(/\s/g, ' ')).toBe(shown)
  })

  it('says where a held-back text came from', () => {
    expect(sourceText('review:0:comment')).toBe(T.sources.reviewComment)
    expect(sourceText('review:12:actual_use')).toBe(T.sources.reviewUse)
    expect(sourceText('lot:demo_lot_1:seller_fisher_group')).toBe(T.sources.fisherGroup)
    expect(sourceText('lot:demo_lot_1:card.taste')).toBe(T.sources.card)
    expect(sourceText('card:species_tuna:limitations[0]')).toBe(T.sources.card)
    expect(sourceText('something:else')).toBe(T.sources.unknown)
  })
})
