import { BUYER } from '@/lib/buyer/strings'
import { FORMATS } from '@/lib/format-lang'
import type { components } from '@/lib/api/schema'

type MatchReason = components['schemas']['MatchReasonResponse']

const T = BUYER.reasons
const F = FORMATS.id

/** Labels for saved choices, e.g. `fried, fish balls` -> `digoreng, bakso ikan`. */
function choices(list: string): string {
  return list
    .split(', ')
    .map((value) => BUYER.profile.chips[value] ?? value)
    .join(', ')
}

const price = (text: string) => F.rupiahPerKg(Number(text.replace(/\./g, '')))
const weight = (text: string) => F.kilograms(Number(text))
const distance = (text: string) => F.kilometres(Number(text))

/** Every sentence services/matching.py writes, by criterion. */
const SENTENCES: Record<string, [RegExp, (...groups: string[]) => string][]> = {
  intended_use: [
    [/^You did not choose an intended use$/, () => T.useNone],
    [/^Suits how you use fish: (.+)$/, (uses) => T.useMet(choices(uses))],
    [/^Its card lists none of your uses$/, () => T.useMissed],
  ],
  characteristics: [
    [/^You did not choose any characteristics$/, () => T.qualityNone],
    [/^Has the qualities you want: (.+)$/, (qualities) => T.qualityMet(choices(qualities))],
    [/^Its taste and texture differ from what you asked for$/, () => T.qualityMissed],
  ],
  business_type: [
    [/^Its card names (.+) among its buyers$/, (type) => T.businessMet(T.businessTypes[type] ?? type)],
    [/^Its card does not name (.+) among its buyers$/, (type) => T.businessMissed(T.businessTypes[type] ?? type)],
  ],
  price: [
    [/^Starts at Rp ([\d.]+)\/kg, no price limit set$/, (p) => T.priceNoLimit(price(p))],
    [/^Starts at Rp ([\d.]+)\/kg, within your limit$/, (p) => T.priceMet(price(p))],
    [/^Starts at Rp ([\d.]+)\/kg, above your Rp ([\d.]+)\/kg limit$/, (p, limit) => T.priceMissed(price(p), price(limit))],
  ],
  volume: [
    [/^([\d.]+) kg available, no minimum set$/, (q) => T.volumeNoLimit(weight(q))],
    [/^([\d.]+) kg available, meets your minimum$/, (q) => T.volumeMet(weight(q))],
    [/^([\d.]+) kg available, below your ([\d.]+) kg minimum$/, (q, min) => T.volumeMissed(weight(q), weight(min))],
  ],
  distance: [
    [/^Landing point location unknown$/, () => T.distanceUnknown],
    [/^Landed (\d+) km from you$/, (d) => T.distanceMet(distance(d))],
    [/^Landed (\d+) km from you, beyond the (\d+) km radius$/, (d, radius) => T.distanceMissed(distance(d), distance(radius))],
  ],
}

/**
 * A match reason in Indonesian. The API words them in English, so the sentence
 * is recognised and reworded; one it does not recognise becomes a plain
 * met / not met line rather than English in the middle of the page.
 */
export function reasonInIndonesian(reason: MatchReason): MatchReason {
  return { ...reason, detail: detail(reason), value: value(reason) }
}

function detail({ criterion, met, detail: text }: MatchReason): string {
  for (const [pattern, write] of SENTENCES[criterion] ?? []) {
    const found = pattern.exec(text)
    if (found) return write(...found.slice(1))
  }
  const fallback = T.fallback[criterion]
  return fallback ? fallback[met ? 0 : 1] : text
}

/** The second line: the buyer's own choices, or the lot's figure. */
function value({ criterion, value: text }: MatchReason): string | null | undefined {
  if (!text) return text
  if (criterion === 'intended_use' || criterion === 'characteristics') return choices(text)
  if (criterion === 'business_type') return T.businessTypes[text] ?? text
  if (criterion === 'price' && Number.isFinite(Number(text))) return F.rupiahPerKg(Number(text))
  const figure = /^([\d.]+) kg$/.exec(text)
  return figure ? weight(figure[1]) : text
}
