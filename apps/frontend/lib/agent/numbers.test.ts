import { describe, expect, it } from 'vitest'
import { parseKilos, parseRupiah } from './numbers'

describe('parseRupiah', () => {
  it.each([
    ['85000', '85000'], ['85.000', '85000'], ['Rp 85.000', '85000'], ['rp85.000', '85000'],
    ['85.000,00', '85000'], ['10.000.000', '10000000'], [' 4.000.000 ', '4000000'],
  ])('%s -> %s', (text, want) => expect(parseRupiah(text)).toBe(want))

  it.each(['85.000,50', '85,000', '85.00', '8.5000', '1.0.0', 'abc', '', '85.000,'])('refuses %j', (text) =>
    expect(parseRupiah(text)).toBeNull())
})

describe('parseKilos', () => {
  it.each([
    ['50', '50'], ['12,5', '12.5'], ['12.5', '12.5'], ['1.000', '1000'], ['1.250,5', '1250.5'],
    ['1.250,50', '1250.5'], ['0,25', '0.25'],
  ])('%s -> %s', (text, want) => expect(parseKilos(text)).toBe(want))

  it.each(['1,500', '1.0.0', '1,2,3', '12.', 'x'])('refuses %j', (text) => expect(parseKilos(text)).toBeNull())
})
