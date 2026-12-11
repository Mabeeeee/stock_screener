import { describe, expect, it } from 'vitest'
import type { Announcement, Announcements, InsiderSummary } from './api'
import {
  applyFilter,
  dayAndTime,
  filterOptions,
  groupByMonth,
  insiderLine,
  insiderTone,
  paginate,
} from './announcements'

const nbsp = (s: string) => s.replace(/[  ]/g, ' ')

function item(over: Partial<Announcement>): Announcement {
  return {
    id: 1,
    category: 'RESULTS',
    published_at: '2026-11-18T16:45:00Z',
    title: 'Résultats',
    subtype: null,
    publisher: null,
    url: null,
    alt_url: null,
    language: 'fr',
    source: 'INFO_FINANCIERE',
    pending: false,
    insider: null,
    ...over,
  }
}

function summary(over: Partial<InsiderSummary>): InsiderSummary {
  return {
    person: 'X',
    kind: 'buy',
    natures: ['Acquisition'],
    volume: 233674,
    amount: 21_373_000,
    average_price: 91.4655,
    currency: 'EUR',
    first_date: '2026-11-24',
    last_date: '2026-11-25',
    instrument: 'Action',
    ...over,
  }
}

describe('filtres', () => {
  it('libellés avec le nombre d’annonces', () => {
    const data = {
      counts: { ALL: 5, RESULTS: 1, RELEASE: 0, PRESS: 2, SECURITY: 1, INSIDER: 1 },
    } as Announcements
    expect(filterOptions(data).map((o) => o.label)).toEqual([
      'Tout (5)',
      'Résultats (1)',
      'Communiqués (0)',
      'Presse (2)',
      'Vie du titre (1)',
      'Dirigeants (1)',
    ])
  })
  it('filtre par catégorie', () => {
    const items = [item({ id: 1 }), item({ id: 2, category: 'PRESS' })]
    expect(applyFilter(items, 'ALL')).toHaveLength(2)
    expect(applyFilter(items, 'PRESS').map((i) => i.id)).toEqual([2])
  })
})

describe('dates à l’heure de Paris', () => {
  it('groupes par mois, minuit UTC du 1er compté dans le mois de Paris', () => {
    const groups = groupByMonth([
      item({ id: 1, published_at: '2026-12-01T00:30:00Z' }),
      item({ id: 2, published_at: '2026-11-30T23:30:00Z' }), // 1er décembre à Paris
      item({ id: 3, published_at: '2026-11-18T16:45:00Z' }),
    ])
    expect(groups.map((g) => [g.label, g.items.map((i) => i.id)])).toEqual([
      ['Décembre 2026', [1, 2]],
      ['Novembre 2026', [3]],
    ])
  })
  it('jour et heure', () => {
    expect(dayAndTime('2026-11-18T16:45:00Z')).toEqual({ day: '18 nov.', time: '17:45' })
  })
})

describe('déclarations des dirigeants', () => {
  it('achat avec montant et cours moyen', () => {
    expect(nbsp(insiderLine(summary({})))).toBe('Achat · 233 674 actions · 21,4 M€ (cours moyen 91,47 €)')
    expect(insiderTone(summary({}))).toBe('up')
  })
  it('attribution gratuite : libellé de la déclaration, sans montant', () => {
    const s = summary({
      kind: 'other',
      natures: ['Acquisition d’actions de performance'],
      volume: 345,
      amount: null,
      average_price: null,
    })
    expect(nbsp(insiderLine(s))).toBe('Acquisition d’actions de performance · 345 actions')
    expect(insiderTone(s)).toBe('neutral')
  })
  it('vente, autre instrument', () => {
    const s = summary({ kind: 'sell', instrument: 'Option', amount: null, volume: 10 })
    expect(nbsp(insiderLine(s))).toBe('Vente · 10 titres (option)')
    expect(insiderTone(s)).toBe('down')
  })
})

describe('pagination', () => {
  const items = Array.from({ length: 23 }, (_, i) => i)
  it('10 par page, la dernière incomplète', () => {
    expect(paginate(items, 1)).toEqual({ items: items.slice(0, 10), page: 1, pages: 3 })
    expect(paginate(items, 3).items).toEqual([20, 21, 22])
  })
  it('page ramenée dans les bornes', () => {
    expect(paginate(items, 9).page).toBe(3)
    expect(paginate(items, 0).page).toBe(1)
    expect(paginate([], 1)).toEqual({ items: [], page: 1, pages: 1 })
  })
})
