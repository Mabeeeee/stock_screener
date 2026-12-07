import { describe, expect, it } from 'vitest'
import {
  barChange,
  distanceToSegment,
  formatVolume,
  fromHigh,
  logicalToTime,
  moveActive,
  parseInstrumentId,
  quoteMoment,
  rangePosition,
  signedPrice,
  timeToLogical,
  toSeconds,
} from './analysis'

describe('identifiant dans l’URL', () => {
  it('accepte un entier positif', () => {
    expect(parseInstrumentId('42')).toBe(42)
  })
  it('refuse le reste', () => {
    for (const bad of [null, '', '0', '-3', '4.2', 'abc', '42abc', '99999999999999999999']) {
      expect(parseInstrumentId(bad)).toBeNull()
    }
  })
})

describe('navigation au clavier', () => {
  it('descend puis revient au champ après le dernier', () => {
    expect(moveActive(-1, 3, 'ArrowDown')).toBe(0)
    expect(moveActive(1, 3, 'ArrowDown')).toBe(2)
    expect(moveActive(2, 3, 'ArrowDown')).toBe(-1)
  })
  it('remonte depuis le champ vers le dernier', () => {
    expect(moveActive(-1, 3, 'ArrowUp')).toBe(2)
    expect(moveActive(0, 3, 'ArrowUp')).toBe(-1)
  })
  it('liste vide : reste sur le champ', () => {
    expect(moveActive(-1, 0, 'ArrowDown')).toBe(-1)
  })
})

describe('fiche', () => {
  it('variation signée dans la devise', () => {
    expect(signedPrice(2.05, 'EUR')).toBe('+2,05 €')
    expect(signedPrice(-0.85, 'USD')).toBe('−0,85 $US')
  })
  it('volumes compacts', () => {
    expect(formatVolume(845)).toBe('845')
    expect(formatVolume(12_340)).toBe('12,3 k')
    expect(formatVolume(1_234_567)).toBe('1,2 M')
    expect(formatVolume(null)).toBe('—')
  })
  it('moment du cours à l’heure de Paris, sans heure pour le quotidien', () => {
    expect(quoteMoment('2026-12-04T15:00:00Z')).toBe('4 déc. 2026, 16:00')
    expect(quoteMoment('2026-07-03T13:35:00Z')).toBe('3 juil. 2026, 15:35')
    expect(quoteMoment('2026-12-04T00:00:00Z')).toBe('4 déc. 2026')
  })
  it('place dans l’intervalle 52 semaines', () => {
    expect(rangePosition(150, 100, 200)).toBe(0.5)
    expect(rangePosition(250, 100, 200)).toBe(1)
    expect(rangePosition(100, 100, 100)).toBeNull()
    expect(fromHigh(180, 200)).toBeCloseTo(-0.1)
    expect(fromHigh(210, 200)).toBe(0)
  })
})

describe('graphique', () => {
  const day = 86_400
  const times = [0, day, 2 * day, 5 * day] // jeudi, vendredi… lundi

  it('dates à minuit UTC', () => {
    expect(toSeconds('2026-12-04')).toBe(Date.UTC(2026, 11, 4) / 1000)
    expect(toSeconds(1234)).toBe(1234)
  })
  it('instant → index logique, avec interpolation et prolongement', () => {
    expect(timeToLogical(day, times)).toBe(1)
    expect(timeToLogical(1.5 * day, times)).toBe(1.5)
    expect(timeToLogical(3.5 * day, times)).toBe(2.5)
    expect(timeToLogical(8 * day, times)).toBe(4)
    expect(timeToLogical(-day, times)).toBe(-1)
    expect(timeToLogical(5, [])).toBeNull()
  })
  it('index logique → instant', () => {
    expect(logicalToTime(1.5, times)).toBe(1.5 * day)
    expect(logicalToTime(4, times)).toBe(8 * day)
    expect(logicalToTime(-1, times)).toBe(-day)
    for (const t of [0.3 * day, 2 * day, 4 * day]) {
      expect(logicalToTime(timeToLogical(t, times)!, times)).toBe(t)
    }
  })
  it('distance au segment', () => {
    expect(distanceToSegment({ x: 5, y: 3 }, { x: 0, y: 0 }, { x: 10, y: 0 })).toBe(3)
    expect(distanceToSegment({ x: 14, y: 3 }, { x: 0, y: 0 }, { x: 10, y: 0 })).toBe(5)
    expect(distanceToSegment({ x: 1, y: 1 }, { x: 0, y: 0 }, { x: 0, y: 0 })).toBeCloseTo(Math.SQRT2)
  })
  it('variation d’une barre', () => {
    const bars = [
      { open: 100, close: 102 },
      { open: 101, close: 99.96 },
    ]
    expect(barChange(bars, 0)).toBeCloseTo(0.02)
    expect(barChange(bars, 1)).toBeCloseTo(-0.02)
    expect(barChange(bars, 2)).toBeNull()
  })
})
