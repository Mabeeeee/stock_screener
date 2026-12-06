import { describe, expect, it } from 'vitest'
import { badge, fmt, formatPrice, parisIso, toDecimal } from './format'

const plain = (s: string) => s.replace(/[  ]/g, ' ')

describe('formats', () => {
  it('cours dans la devise de cotation', () => {
    expect(plain(formatPrice(171.7, 'EUR'))).toBe('171,70 €')
    expect(plain(formatPrice(0.2255, 'EUR'))).toBe('0,2255 €')
    expect(plain(formatPrice(4.042, 'EUR'))).toBe('4,042 €')
    expect(plain(formatPrice(75.5, 'USD'))).toBe('75,50 $US')
    expect(plain(formatPrice(2500, 'GBp'))).toBe('2 500,00 GBp')
    expect(formatPrice(null, 'EUR')).toBe('—')
  })

  it('montants signés', () => {
    expect(fmt.signedPct(0.0215)).toBe('+2,15 %')
    expect(plain(fmt.signedEur(-1234.4))).toBe('−1 234 €')
  })

  it('pastilles', () => {
    expect(badge('EL.PA', 'EssilorLuxottica')).toBe('EL')
    expect(badge('ASML.AS', 'ASML Holding')).toBe('ASML')
    expect(badge('ALHAF.PA', 'Haffner Energy')).toBe('ALHA')
    expect(badge(null, 'Sans Ticker Connu')).toBe('STC')
  })

  it('saisie et heure de Paris', () => {
    expect(toDecimal('1 175,40')).toBe('1175.40')
    expect(parisIso('2026-11-20', '16:49:47')).toBe('2026-11-20T16:49:47+01:00')
    expect(parisIso('2026-05-11', '15:16:58')).toBe('2026-05-11T15:16:58+02:00')
    expect(parisIso('2026-03-29', '03:30')).toBe('2026-03-29T03:30:00+02:00')
  })
})
