import { describe, expect, it } from 'vitest'
import type { Fundamentals } from './api'
import {
  barLayout,
  barPath,
  chartOptions,
  compactAmount,
  formatValue,
  formatRatio,
  keyFigures,
  labelOf,
  leverageTone,
  multiple,
  pct,
  perShare,
  rowValues,
  ratioTone,
  signedPct,
  yearOnYear,
} from './research'

const nbsp = (s: string) => s.replace(/[  ]/g, ' ')

describe('montants compacts', () => {
  it('milliards, millions, milliers', () => {
    expect(nbsp(compactAmount(80_807e6, 'EUR'))).toBe('80,8 Md€')
    expect(nbsp(compactAmount(592_319_000, 'EUR'))).toBe('592,3 M€')
    expect(nbsp(compactAmount(45_000, 'USD'))).toBe('45,0 k$')
    expect(nbsp(compactAmount(12, 'EUR'))).toBe('12,0 €')
  })
  it('négatif avec le vrai signe moins', () => {
    expect(nbsp(compactAmount(-220_023_000, 'EUR'))).toBe('−220,0 M€')
  })
  it('devise en code, devise inconnue, valeur absente', () => {
    expect(nbsp(compactAmount(2.5e9, 'CHF'))).toBe('2,5 Md CHF')
    expect(nbsp(compactAmount(2.5e9, null))).toBe('2,5 Md')
    expect(compactAmount(null, 'EUR')).toBe('—')
  })
})

describe('ratios', () => {
  it('pourcentages, variations, multiples, par action', () => {
    expect(nbsp(pct(0.1875))).toBe('18,8 %')
    expect(nbsp(pct(-0.371))).toBe('−37,1 %')
    expect(nbsp(signedPct(0.25))).toBe('+25,0 %')
    expect(nbsp(signedPct(-0.089))).toBe('−8,9 %')
    expect(multiple(1.5)).toBe('1,5×')
    expect(multiple(-0.608)).toBe('−0,6×')
    expect(nbsp(perShare(10.472, 'EUR'))).toBe('10,47 €')
    expect(nbsp(perShare(-6.164, 'EUR'))).toBe('−6,16 €')
  })
  it('format selon la clé', () => {
    expect(formatRatio('net_debt_to_ebitda', 1.2, 'EUR')).toBe('1,2×')
    expect(nbsp(formatRatio('eps', 2, 'EUR'))).toBe('2,00 €')
    expect(nbsp(formatRatio('revenue_growth', 0.1, 'EUR'))).toBe('+10,0 %')
    expect(nbsp(formatRatio('roe', 0.1, 'EUR'))).toBe('10,0 %')
    expect(formatRatio('roe', null, 'EUR')).toBe('n.s.')
  })
  it('couleurs', () => {
    expect(ratioTone('net_debt_to_ebitda', 4, 'high')).toBe('down')
    expect(ratioTone('net_debt_to_ebitda', -0.5, 'net_cash')).toBe('up')
    expect(ratioTone('revenue_growth', -0.1, null)).toBe('down')
    expect(ratioTone('ebitda_margin', 0.2, null)).toBe('neutral')
    expect(ratioTone('net_margin', -0.2, null)).toBe('down')
    expect(leverageTone('moderate')).toBe('neutral')
  })
})

describe('libellés', () => {
  it('selon le profil', () => {
    expect(labelOf('revenue', 'industrial')).toBe("Chiffre d'affaires")
    expect(labelOf('revenue', 'financial')).toBe('Revenus')
    expect(labelOf('inconnu', 'industrial')).toBe('inconnu')
  })
})

function data(over: Partial<Fundamentals>): Fundamentals {
  return {
    instrument_id: 1,
    name: 'X',
    ticker: 'X.PA',
    status: 'ok',
    profile: 'industrial',
    sector: null,
    industry: null,
    currency: 'EUR',
    source: 'yfinance',
    fetched_at: null,
    error: null,
    years: [
      { period_end: '2024-12-31', label: '2024' },
      { period_end: '2025-12-31', label: '2025' },
    ],
    amounts: [
      { key: 'revenue', values: [800e6, 1e9], estimated: [false, false] },
      { key: 'free_cash_flow', values: [90e6, 120e6], estimated: [false, true] },
      { key: 'net_income', values: [90e6, -1e6], estimated: [false, false] },
    ],
    ratios: [
      { key: 'ebitda_margin', values: [0.19, 0.2], estimated: [false, false] },
      { key: 'net_debt_to_ebitda', values: [1.2, 1.5], estimated: [false, false] },
      { key: 'roe', values: [0.1, 0.12], estimated: [false, false] },
      { key: 'equity_to_assets', values: [0.05, 0.045], estimated: [false, false] },
    ],
    leverage: ['low', 'low'],
    revenue_cagr: { value: 0.25, years: 1, first: '2024', last: '2025' },
    not_applicable: [],
    ...over,
  }
}

describe('chiffres clés', () => {
  it('industrielle : CA, croissance, marge, levier, FCF', () => {
    const k = keyFigures(data({}))
    expect(k.map((x) => x.label)).toEqual([
      "Chiffre d'affaires",
      'CA : croissance annuelle moyenne',
      "Marge d'EBITDA",
      'Dette nette / EBITDA',
      'Free cash-flow',
    ])
    expect(nbsp(k[0].value)).toBe('1,0 Md€')
    expect(k[1].detail).toBe('2024 → 2025')
    expect(k[3]).toMatchObject({ value: '1,5×', detail: 'confortable', tone: 'up' })
  })
  it('trésorerie nette sans EBITDA positif', () => {
    const k = keyFigures(
      data({
        ratios: [{ key: 'net_debt_to_ebitda', values: [null], estimated: [false] }],
        leverage: ['net_cash'],
        revenue_cagr: null,
      }),
    )
    expect(k[1].value).toBe('n.s.')
    expect(k[3]).toMatchObject({ value: 'Trésorerie nette', tone: 'up' })
  })
  it('financière : revenus, RN, ROE, fonds propres / bilan', () => {
    const k = keyFigures(data({ profile: 'financial', leverage: [null, null] }))
    expect(k.map((x) => x.label)).toEqual([
      'Revenus',
      'Revenus : croissance annuelle moyenne',
      'Résultat net',
      'ROE',
      'Fonds propres / bilan',
    ])
    expect(k[2].tone).toBe('down')
    expect(nbsp(k[4].value)).toBe('4,5 %')
  })
})

describe('graphique d’évolution', () => {
  it('options : postes puis ratios, sans lignes vides', () => {
    const d = data({
      amounts: [
        { key: 'revenue', values: [1, 2], estimated: [false, false] },
        { key: 'ebitda', values: [null, null], estimated: [false, false] },
      ],
      ratios: [{ key: 'roe', values: [0.1, null], estimated: [false, false] }],
    })
    expect(chartOptions(d)).toEqual([
      { key: 'revenue', label: "Chiffre d'affaires", group: 'amounts' },
      { key: 'roe', label: 'ROE', group: 'ratios' },
    ])
    expect(rowValues(d, 'roe')).toEqual([0.1, null])
    expect(rowValues(d, 'inconnu')).toBeNull()
    expect(nbsp(formatValue(d, 'revenue', 2e9))).toBe('2,0 Md€')
    expect(nbsp(formatValue(d, 'roe', 0.1))).toBe('10,0 %')
  })
  it('barres positives : zéro en bas, la plus grande touche le haut', () => {
    const { bars, zeroY } = barLayout([50, 100, null], 300, 200, { top: 20, bottom: 20 })
    expect(zeroY).toBe(180)
    expect(bars[1]).toMatchObject({ y: 20, height: 160, negative: false })
    expect(bars[0]).toMatchObject({ y: 100, height: 80 })
    expect(bars[2]).toMatchObject({ height: 0, value: null })
    expect(bars[0].x + bars[0].width / 2).toBe(50) // centrée dans sa colonne
  })
  it('barres négatives : sous le zéro', () => {
    const { bars, zeroY } = barLayout([100, -50], 200, 200, { top: 0, bottom: 0 })
    expect(bars[1].negative).toBe(true)
    expect(bars[1].y).toBe(zeroY)
    expect(bars[0].y + bars[0].height).toBe(zeroY)
  })
  it('tout à zéro ou vide : pas de division par zéro', () => {
    expect(barLayout([0, 0], 100, 100).bars[0].height).toBe(0)
    expect(barLayout([], 100, 100).bars).toEqual([])
  })
  it('chemin arrondi, vide sans hauteur', () => {
    const { bars } = barLayout([100, -50], 200, 200, { top: 0, bottom: 0 })
    expect(barPath(bars[0])).toMatch(/^M.*Z$/)
    expect(barPath({ ...bars[0], height: 0 })).toBe('')
  })
  it('variation sur un an', () => {
    expect(yearOnYear([100, 120], 1)).toBeCloseTo(0.2)
    expect(yearOnYear([100, 120], 0)).toBeNull()
    expect(yearOnYear([-5, 10], 1)).toBeNull()
    expect(yearOnYear([null, 10], 1)).toBeNull()
  })
})
