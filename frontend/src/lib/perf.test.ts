import { describe, expect, it } from 'vitest'
import type { PerfPoint, Performance } from './api'
import { axisLabel, dayTitle, periodChange, plotted, pointLabel, tickLabel, toDate } from './perf'

const point = (time: number | string, gain = 0, ret = 0): PerfPoint => ({
  time,
  value_eur: 1000,
  gain_eur: gain,
  return_pct: ret,
})

// 4 déc. 2026, 15:35 à Paris (14:35 UTC, heure d'hiver)
const FRI_1535 = Date.UTC(2026, 11, 4, 14, 35) / 1000

describe('valeurs tracées', () => {
  it('en % ou en €', () => {
    expect(plotted(point(1, 120.5, 0.0215), 'pct')).toBeCloseTo(2.15)
    expect(plotted(point(1, 120.5, 0.0215), 'eur')).toBe(120.5)
  })

  it('variation de la période', () => {
    const perf = { return_pct: -0.0123, gain_eur: 1234.4 } as Performance
    expect(periodChange(perf, 'pct')).toBe('−1,23 %')
    expect(periodChange(perf, 'eur').replace(/\s/g, ' ')).toBe('+1 234 €')
  })

  it('graduations', () => {
    expect(axisLabel(2.5, 'pct')).toBe('+2,5 %')
    expect(axisLabel(0, 'pct')).toBe('0,0 %')
    expect(axisLabel(-1200, 'eur').replace(/\s/g, ' ')).toBe('−1 200 €')
  })
})

describe('temps à l’heure de Paris', () => {
  it('secondes UTC et dates', () => {
    expect(toDate(FRI_1535).toISOString()).toBe('2026-12-04T14:35:00.000Z')
    expect(toDate('2026-12-04').toISOString()).toBe('2026-12-04T12:00:00.000Z')
    expect(toDate({ year: 2026, month: 12, day: 4 }).toISOString()).toBe('2026-12-04T12:00:00.000Z')
  })

  it('graduations de l’axe du temps', () => {
    expect(tickLabel(FRI_1535, 3)).toBe('15:35') // et non 14:35 (UTC)
    expect(tickLabel(Date.UTC(2026, 6, 3, 7, 0) / 1000, 3)).toBe('09:00') // heure d'été
    expect(tickLabel('2026-12-04', 2)).toBe('4 déc.')
    expect(tickLabel(Date.UTC(2026, 11, 1, 8) / 1000, 1)).toBe('1 déc.') // intraday : jour, pas « déc. »
    expect(tickLabel('2026-03-02', 1)).toBe('mars')
    expect(tickLabel('2026-01-05', 1)).toBe('janv. 2026')
    expect(tickLabel('2026-01-05', 0)).toBe('2026')
  })

  it('libellé du point survolé', () => {
    expect(pointLabel(FRI_1535)).toBe('ven. 4 déc., 15:35')
    expect(pointLabel('2026-12-04')).toBe('ven. 4 déc. 2026')
  })

  it('séance affichée pour la période Jour', () => {
    const points = [point(FRI_1535 - 3600), point(FRI_1535)]
    expect(dayTitle(points, new Date(Date.UTC(2026, 11, 4, 16)))).toBe("aujourd'hui")
    expect(dayTitle(points, new Date(Date.UTC(2026, 11, 6, 10)))).toBe('séance du vendredi 4 déc.')
    expect(dayTitle([], new Date())).toBe("aujourd'hui")
  })
})
