import { count, kg, rp, when } from '@/lib/agent/format'
import * as en from '@/lib/format'
import type { Lang } from '@/lib/strings/shared'

/**
 * The number and time formats of each language, for components shared by buyers
 * and operators. Indonesian follows docs/writing-style.md: `Rp68.000/kg`,
 * `12,5 kg`, `19 Des, 12.51`.
 */
export interface Formats {
  rupiah: (value: number) => string
  rupiahPerKg: (value: number) => string
  kilograms: (value: number) => string
  kilometres: (value: number) => string
  oneDecimalPlace: (value: number) => string
  dateTime: (iso: string) => string
  countdown: (msRemaining: number) => string
}

const NBSP = '\u00a0'
/** Stops `Rp68.000/kg` breaking at the slash. */
const WORD_JOINER = '\u2060'

const decimal = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 1 })

const ID: Formats = {
  rupiah: rp,
  rupiahPerKg: (value) => `${rp(value)}${WORD_JOINER}/kg`,
  kilograms: kg,
  kilometres: (value) => `${count(Math.round(value))}${NBSP}km`,
  oneDecimalPlace: (value) => decimal.format(value),
  dateTime: when,
  /** `3 jam 12 menit`, `4 menit 32 detik` under an hour, `32 detik` at the end. */
  countdown: (msRemaining) => {
    const total = Math.max(0, Math.floor(msRemaining / 1000))
    const hours = Math.floor(total / 3600)
    const minutes = Math.floor((total % 3600) / 60)
    if (hours >= 1) return `${hours} jam ${minutes} menit`
    const seconds = `${total % 60} detik`
    return minutes ? `${minutes} menit ${seconds}` : seconds
  },
}

export const FORMATS: Record<Lang, Formats> = { en, id: ID }
