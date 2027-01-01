import { describe, expect, it } from 'vitest'
import { isoToWibInput, kg, rp, speciesName, speciesTitle, timeLeft, when, whenWithDay, wibInputToIso } from './format'

// kg() joins number and unit with a no-break space on purpose, and some runtimes put
// narrow no-break spaces in Intl output; compare on ordinary spaces.
const plain = (s: string) => s.replace(/[\u00a0\u202f]/g, ' ')

describe('money and weight', () => {
  it('formats API decimal strings as whole rupiah with dot grouping', () => {
    expect(rp('1675000.00')).toBe('Rp1.675.000')
    expect(rp(85000)).toBe('Rp85.000')
    expect(rp('59999.99')).toBe('Rp60.000')
    expect(rp(null)).toBe('Rp0')
  })

  it('formats kilograms with a decimal comma', () => {
    expect(plain(kg('25.000'))).toBe('25 kg')
    expect(plain(kg('12.5'))).toBe('12,5 kg')
  })
})

describe('time in WIB', () => {
  it('shows times in Jakarta whatever the machine zone', () => {
    // 16:59 UTC is 23:59 WIB on the same day.
    expect(plain(when('2026-12-21T16:59:00Z'))).toBe('21 Des, 23.59')
    expect(plain(whenWithDay('2026-12-21T16:59:00Z'))).toBe('Senin, 21 Des, 23.59')
  })

  it('crosses midnight into the next WIB day', () => {
    expect(plain(when('2026-12-21T17:30:00Z'))).toBe('22 Des, 00.30')
  })

  it('round-trips a datetime-local value through the +07:00 offset the API needs', () => {
    expect(wibInputToIso('2026-12-19T12:51')).toBe('2026-12-19T12:51:00+07:00')
    expect(isoToWibInput('2026-12-19T05:51:00Z')).toBe('2026-12-19T12:51')
    expect(isoToWibInput(wibInputToIso('2026-12-31T23:59'))).toBe('2026-12-31T23:59')
    expect(isoToWibInput('2026-12-19T17:00:00Z')).toBe('2026-12-20T00:00') // midnight, never "24"
  })
})

describe('countdown', () => {
  it.each([
    [30_000, 'kurang dari 1 menit lagi'],
    [42 * 60_000, '42 menit lagi'],
    [60 * 60_000, '1 jam lagi'],
    [72 * 60_000, '1 jam 12 menit lagi'],
    [47 * 3600_000 + 59 * 60_000, '47 jam 59 menit lagi'],
    [48 * 3600_000, '2 hari lagi'],
  ])('%d ms -> %s', (ms, text) => {
    expect(timeLeft(ms)).toBe(text)
  })
})

describe('species names', () => {
  it('uses the local market name, lower-case in a sentence and capitalised as a title', () => {
    expect(speciesName('species_tenggiri')).toBe('tenggiri')
    expect(speciesTitle('species_tenggiri')).toBe('Tenggiri')
  })
})
