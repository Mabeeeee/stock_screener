// Poches : fonctions pures de l'écran (testées par Vitest, pockets.test.ts).
import type { PocketCard, PositionLine, WatchLine } from './api'
import { fmt } from './format'
import type { Unit } from './perf'

/** Variation d'une carte sur la période ; « — » sans historique. */
export function cardChange(card: PocketCard, unit: Unit): string {
  if (card.return_pct === null) return '—'
  return unit === 'pct' ? fmt.signedPct(card.return_pct) : fmt.signedEur(card.gain_eur)
}

/** « 4 valeurs » ou « 4 valeurs · 1 suivie » (non détenues). */
export function cardMeta(card: PocketCard): string {
  const values = `${card.count} valeur${card.count > 1 ? 's' : ''}`
  const followed = card.count - card.held
  if (!followed) return values
  return `${values} · ${followed} suivie${followed > 1 ? 's' : ''}`
}

export interface Choice {
  instrument_id: number
  name: string
  ticker: string | null
  held: boolean
}

/**
 * Valeurs proposées dans la modale : les positions détenues, puis les valeurs déjà dans la
 * poche mais non détenues, puis celles ajoutées par la recherche ; sans doublon, par nom.
 */
export function modalChoices(
  positions: Pick<PositionLine, 'instrument_id' | 'name' | 'ticker'>[],
  extra: Pick<WatchLine, 'instrument_id' | 'name' | 'ticker'>[],
): Choice[] {
  const seen = new Set<number>()
  const byName = (a: Choice, b: Choice) => a.name.localeCompare(b.name, 'fr', { sensitivity: 'base' })
  const held = positions
    .filter((p) => !seen.has(p.instrument_id) && seen.add(p.instrument_id))
    .map((p) => ({ instrument_id: p.instrument_id, name: p.name, ticker: p.ticker, held: true }))
    .sort(byName)
  const others = extra
    .filter((p) => !seen.has(p.instrument_id) && seen.add(p.instrument_id))
    .map((p) => ({ instrument_id: p.instrument_id, name: p.name, ticker: p.ticker, held: false }))
    .sort(byName)
  return [...held, ...others]
}

/** Poche à afficher : celle mémorisée si elle existe encore, sinon la première. */
export function selectedPocket(cards: PocketCard[], remembered: number | null): number | null {
  if (remembered !== null && cards.some((c) => c.id === remembered)) return remembered
  return cards[0]?.id ?? null
}
