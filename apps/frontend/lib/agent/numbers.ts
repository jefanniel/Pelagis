/**
 * Numbers as Indonesian buyers type them: a dot groups thousands, a comma marks
 * decimals (`85.000`, `1.250,5`). Input that could be read two ways, such as
 * `1,500` (one and a half, or fifteen hundred?), is refused, never guessed.
 */

type Parsed = { whole: string; fraction: string }

function parse(text: string, dotDecimal: boolean): Parsed | null {
  const t = text.replace(/\s/g, '')
  if (!/^[\d.,]+$/.test(t) || (t.match(/,/g) ?? []).length > 1) return null
  const [whole, fraction = ''] = t.split(',')
  if (t.includes(',')) {
    if (!/^\d+$/.test(fraction)) return null
    // `1,500` with no thousands dot reads as English thousands just as easily.
    if (!whole.includes('.') && fraction.length === 3) return null
  }
  if (/^\d+$/.test(whole)) return { whole, fraction }
  if (/^\d{1,3}(\.\d{3})+$/.test(whole)) return { whole: whole.replace(/\./g, ''), fraction }
  // `12.5` kg: one dot that cannot be a thousands dot is a decimal point. Never
  // for rupiah, where `85.00` is far likelier a mistyped `85.000` than Rp85.
  if (dotDecimal && !t.includes(',') && /^\d+\.\d{1,2}$/.test(whole)) {
    const [w, f] = whole.split('.')
    return { whole: w, fraction: f }
  }
  return null
}

/** `85.000`, `Rp 85.000`, `85.000,00` -> `85000`. Rupiah are whole; `85.000,50` -> null. */
export function parseRupiah(text: string): string | null {
  const parsed = parse(text.replace(/^\s*rp\.?/i, ''), false)
  if (parsed === null || /[^0]/.test(parsed.fraction)) return null
  return String(Number(parsed.whole))
}

/** `1.000` -> `1000`, `12,5` -> `12.5`, `1.250,5` -> `1250.5`; ambiguous or malformed -> null. */
export function parseKilos(text: string): string | null {
  const parsed = parse(text, true)
  if (parsed === null) return null
  const whole = String(Number(parsed.whole))
  const fraction = parsed.fraction.replace(/0+$/, '')
  return fraction ? `${whole}.${fraction}` : whole
}
