/**
 * Number and time formatting for the Indonesian agent pages: `Rp1.675.000`,
 * `21 Des, 23.59`, `42 menit lagi`. The rest of the app is English and uses
 * lib/format.ts; these pages follow spec section 9's examples instead.
 *
 * Locale and zone are pinned, so the server render and the browser agree.
 */

import { resolveSpecies } from '@/lib/species'

const LOCALE = 'id-ID'
const ZONE = 'Asia/Jakarta'

const whole = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 })
const kgFormat = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 })
const usdFormat = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 4 })

/** API money is a decimal string. `"1675000.00"` -> `Rp1.675.000`. */
export function rp(value: string | number | null | undefined): string {
  const n = typeof value === 'string' ? Number(value) : (value ?? 0)
  return `Rp${whole.format(Math.round(n))}`
}

/** `"25.000"` -> `25 kg`, `"12.5"` -> `12,5 kg`. */
export function kg(value: string | number): string {
  return `${kgFormat.format(Number(value))} kg`
}

export function usd(value: string): string {
  return usdFormat.format(Number(value))
}

export function count(value: number): string {
  return whole.format(value)
}

const stamp = new Intl.DateTimeFormat(LOCALE, {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
  timeZone: ZONE,
})

const dayStamp = new Intl.DateTimeFormat(LOCALE, {
  weekday: 'long',
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
  timeZone: ZONE,
})

const clock = new Intl.DateTimeFormat(LOCALE, {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
  timeZone: ZONE,
})

/** `19 Des, 10.00` in WIB. */
export function when(iso: string): string {
  return stamp.format(new Date(iso))
}

/** `Senin, 21 Des, 23.59` in WIB: deadlines, where the weekday is how people say it. */
export function whenWithDay(iso: string): string {
  return dayStamp.format(new Date(iso))
}

/** `10.00.42`: step times in Jejak Agen, where seconds matter. */
export function clockTime(iso: string): string {
  return clock.format(new Date(iso))
}

/** Milliseconds left -> `42 menit lagi`, `1 jam 12 menit lagi`, `kurang dari 1 menit lagi`. */
export function timeLeft(ms: number): string {
  if (ms < 60_000) return 'kurang dari 1 menit lagi'
  const minutes = Math.floor(ms / 60_000)
  if (minutes < 60) return `${minutes} menit lagi`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  if (hours >= 48) return `${Math.floor(hours / 24)} hari lagi`
  return rest ? `${hours} jam ${rest} menit lagi` : `${hours} jam lagi`
}

/** Milliseconds since -> `baru saja`, `15 menit lalu`, `2 jam lalu`, `3 hari lalu`. */
export function timeAgo(ms: number): string {
  const minutes = Math.floor(ms / 60_000)
  if (minutes < 1) return 'baru saja'
  if (minutes < 60) return `${minutes} menit lalu`
  const hours = Math.floor(minutes / 60)
  return hours < 48 ? `${hours} jam lalu` : `${Math.floor(hours / 24)} hari lalu`
}

/** `species_tenggiri` -> `tenggiri`: the market name the buyer uses, lower-case inside a sentence. */
export function speciesName(speciesId: string): string {
  const label = speciesId.replace(/^species_/, '')
  return resolveSpecies(label).localName.toLowerCase()
}

/** "20 kg tenggiri, PPI Muara Angke": a lot as the buyer recognises it. */
export function lotName(lot: { species_id: string; quantity_kg: string | number; landing_point: string | null }): string {
  const name = `${kg(lot.quantity_kg)} ${speciesName(lot.species_id)}`
  return lot.landing_point ? `${name}, ${lot.landing_point}` : name
}

/** `species_tenggiri` -> `Tenggiri`, for the start of a line or a title. */
export function speciesTitle(speciesId: string): string {
  const name = speciesName(speciesId)
  return name.charAt(0).toUpperCase() + name.slice(1)
}

/** A `datetime-local` value, read as WIB, -> ISO with the +07:00 offset the API needs. */
export function wibInputToIso(value: string): string {
  return `${value.length === 16 ? `${value}:00` : value}+07:00`
}

/** ISO -> the `YYYY-MM-DDTHH:mm` a `datetime-local` input shows, in WIB. */
export function isoToWibInput(iso: string): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    hour12: false, timeZone: ZONE,
  }).formatToParts(new Date(iso))
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? '00'
  const hour = get('hour') === '24' ? '00' : get('hour')
  return `${get('year')}-${get('month')}-${get('day')}T${hour}:${get('minute')}`
}
