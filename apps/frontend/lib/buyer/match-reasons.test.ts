import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { reasonInIndonesian } from './match-reasons'

/** Plain spaces and no joiner, so an expectation reads as the buyer sees it. */
const plain = (text: string | null | undefined) => (text ?? '').replace(/\u00a0/g, ' ').replace(/\u2060/g, '')

const CASES: [criterion: string, met: boolean, english: string, indonesian: string][] = [
  ['intended_use', false, 'You did not choose an intended use', 'Anda belum memilih cara pengolahan'],
  ['intended_use', true, 'Suits how you use fish: fried, fish balls', 'Cocok dengan yang Anda masak atau jual: digoreng, bakso ikan'],
  ['intended_use', false, 'Its card lists none of your uses', 'Kartu ikan tidak menyebut pengolahan yang Anda pilih'],
  ['characteristics', false, 'You did not choose any characteristics', 'Anda belum memilih rasa dan tekstur'],
  ['characteristics', true, 'Has the qualities you want: savory, white flesh', 'Sesuai rasa dan tekstur yang Anda cari: gurih, daging putih'],
  ['characteristics', false, 'Its taste and texture differ from what you asked for', 'Rasa dan teksturnya berbeda dari yang Anda cari'],
  ['business_type', true, 'Its card names restaurants among its buyers', 'Kartu ikan menyebut restoran sebagai calon pembeli'],
  ['business_type', false, 'Its card does not name seafood retailers among its buyers', 'Kartu ikan tidak menyebut toko ikan sebagai calon pembeli'],
  ['price', true, 'Starts at Rp 68.000/kg, no price limit set', 'Harga awal Rp68.000/kg, Anda tidak memasang batas harga'],
  ['price', true, 'Starts at Rp 68.000/kg, within your limit', 'Harga awal Rp68.000/kg, masih dalam batas Anda'],
  ['price', false, 'Starts at Rp 1.068.000/kg, above your Rp 60.000/kg limit', 'Harga awal Rp1.068.000/kg, di atas batas Anda Rp60.000/kg'],
  ['volume', true, '25 kg available, no minimum set', 'Tersedia 25 kg, Anda tidak memasang jumlah minimal'],
  ['volume', true, '12.5 kg available, meets your minimum', 'Tersedia 12,5 kg, memenuhi jumlah minimal Anda'],
  ['volume', false, '25 kg available, below your 200 kg minimum', 'Tersedia 25 kg, di bawah jumlah minimal Anda 200 kg'],
  ['distance', false, 'Landing point location unknown', 'Lokasi pendaratan tidak diketahui'],
  ['distance', true, 'Landed 37 km from you', 'Didaratkan 37 km dari Anda'],
  ['distance', false, 'Landed 137 km from you, beyond the 100 km radius', 'Didaratkan 137 km dari Anda, di luar jangkauan 100 km'],
]

describe('reasonInIndonesian', () => {
  it.each(CASES)('%s (met: %s): %s', (criterion, met, english, indonesian) => {
    const worded = reasonInIndonesian({ criterion, met, detail: english, value: null })
    expect(plain(worded.detail)).toBe(indonesian)
    expect(worded.met).toBe(met)
  })

  it('formats the second line', () => {
    const value = (criterion: string, text: string) =>
      plain(reasonInIndonesian({ criterion, met: true, detail: '', value: text }).value)
    expect(value('intended_use', 'fried, grilled')).toBe('digoreng, dibakar')
    expect(value('business_type', 'caterers')).toBe('katering')
    expect(value('price', '68000.00')).toBe('Rp68.000/kg')
    expect(value('volume', '12.5 kg')).toBe('12,5 kg')
    expect(value('distance', '37 km')).toBe('37 km')
  })

  it('says met or not met in Indonesian when the API words a reason differently', () => {
    const worded = reasonInIndonesian({ criterion: 'price', met: false, detail: 'Costs too much', value: null })
    expect(worded.detail).toBe('Harga awal di atas batas Anda')
  })

  it('knows every sentence services/matching.py writes', () => {
    const source = readFileSync(new URL('../../../main_api/services/matching.py', import.meta.url), 'utf8')
    for (const fragment of [
      'You did not choose an intended use', 'Suits how you use fish: ', 'Its card lists none of your uses',
      'You did not choose any characteristics', 'Has the qualities you want: ',
      'Its taste and texture differ from what you asked for', 'Its card names {business_label} among its buyers',
      'Its card does not name {business_label} among its buyers', ', no price limit set', ', within your limit',
      ', above your ', ' available, no minimum set', ' available, meets your minimum', ' available, below your ',
      'Landing point location unknown', 'km from you"', 'km from you, beyond the ',
    ]) {
      expect(source).toContain(fragment)
    }
  })
})
