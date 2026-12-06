import { describe, expect, it } from 'vitest'
import type { PocketCard } from './api'
import { cardChange, cardMeta, modalChoices, selectedPocket } from './pockets'

const card = (over: Partial<PocketCard> = {}): PocketCard => ({
  id: 1,
  name: 'Énergie',
  instrument_ids: [1, 2, 3, 4],
  count: 4,
  held: 4,
  value_eur: 5000,
  gain_eur: 123.4,
  return_pct: 0.0215,
  spark: [],
  ...over,
})

describe('cartes', () => {
  it('variation selon l’unité, ou « — » sans historique', () => {
    expect(cardChange(card(), 'pct')).toBe('+2,15 %')
    expect(cardChange(card(), 'eur').replace(/\s/g, ' ')).toBe('+123 €')
    expect(cardChange(card({ return_pct: null }), 'pct')).toBe('—')
  })

  it('nombre de valeurs et valeurs suivies', () => {
    expect(cardMeta(card())).toBe('4 valeurs')
    expect(cardMeta(card({ count: 1, held: 1 }))).toBe('1 valeur')
    expect(cardMeta(card({ held: 3 }))).toBe('4 valeurs · 1 suivie')
    expect(cardMeta(card({ held: 1 }))).toBe('4 valeurs · 3 suivies')
  })

  it('poche affichée', () => {
    const cards = [card({ id: 3 }), card({ id: 7 })]
    expect(selectedPocket(cards, 7)).toBe(7)
    expect(selectedPocket(cards, 99)).toBe(3) // supprimée entre-temps
    expect(selectedPocket(cards, null)).toBe(3)
    expect(selectedPocket([], 7)).toBeNull()
  })
})

describe('modale', () => {
  it('détenues d’abord, puis suivies, sans doublon, par nom', () => {
    const choices = modalChoices(
      [
        { instrument_id: 2, name: 'Schneider', ticker: 'SU.PA' },
        { instrument_id: 1, name: 'ASML', ticker: 'ASML.AS' },
      ],
      [
        { instrument_id: 9, name: 'Nvidia', ticker: 'NVDA' },
        { instrument_id: 2, name: 'Schneider', ticker: 'SU.PA' },
        { instrument_id: 8, name: 'éolien Corp', ticker: null },
      ],
    )
    expect(choices.map((c) => [c.instrument_id, c.held])).toEqual([
      [1, true],
      [2, true],
      [8, false], // « é » trié comme « e »
      [9, false],
    ])
  })
})
