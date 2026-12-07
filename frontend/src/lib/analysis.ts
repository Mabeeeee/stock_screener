// Analyse d'une action : fonctions pures de la barre latérale et de la fiche (testées dans
// analysis.test.ts).
import { formatDate, formatPrice } from './format'

/** Identifiant de valeur lu dans l'URL (`#/analyse/42`) ; null s'il est absent ou invalide. */
export function parseInstrumentId(param: string | null): number | null {
  if (param === null || !/^\d+$/.test(param)) return null
  const id = Number(param)
  return id > 0 && Number.isSafeInteger(id) ? id : null
}

/**
 * Déplacement au clavier dans une liste de `count` résultats : -1 = aucun choisi (le champ de
 * saisie). Les flèches bouclent : après le dernier, on revient au champ.
 */
export function moveActive(active: number, count: number, key: 'ArrowDown' | 'ArrowUp'): number {
  if (count === 0) return -1
  if (key === 'ArrowDown') return active >= count - 1 ? -1 : active + 1
  return active <= -1 ? count - 1 : active - 1
}

// --- Fiche -------------------------------------------------------------------------------

const MINUS = '−'

/** Variation d'un cours dans sa devise : « +2,05 € », « −0,85 $US ». */
export function signedPrice(change: number, currency: string | null): string {
  return `${change >= 0 ? '+' : MINUS}${formatPrice(Math.abs(change), currency)}`
}

const compactNumber = new Intl.NumberFormat('fr-FR', {
  notation: 'compact',
  maximumFractionDigits: 1,
})

/** Volume en nombre de titres : « 845 », « 12,3 k », « 1,2 M ». */
export function formatVolume(volume: number | null): string {
  if (volume === null) return '—'
  return compactNumber.format(Math.round(volume)).replace(/\s?k$/, ' k').replace(/ /g, ' ')
}

const parisMoment = new Intl.DateTimeFormat('fr-FR', {
  timeZone: 'Europe/Paris',
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

/**
 * Moment du cours, à l'heure de Paris : « 4 déc. 2026, 16:00 ». Un cours qui ne vient que du
 * quotidien (barre à minuit UTC) n'a pas d'heure : « 4 déc. 2026 ».
 */
export function quoteMoment(asOf: string): string {
  if (/T00:00:00(\.0+)?(Z|\+00:00)$/.test(asOf)) return formatDate(asOf.slice(0, 10))
  return parisMoment.format(new Date(asOf))
}

/**
 * Place du cours entre le plus bas et le plus haut sur 52 semaines : 0 au plus bas, 1 au plus
 * haut (borné). null si l'intervalle est inconnu ou vide.
 */
export function rangePosition(price: number, low: number, high: number): number | null {
  if (!(high > low)) return null
  return Math.min(1, Math.max(0, (price - low) / (high - low)))
}

/** Écart au plus haut sur 52 semaines (ratio négatif ou nul) : « à −12,4 % du plus haut ». */
export function fromHigh(price: number, high: number): number | null {
  return high > 0 ? Math.min(0, price / high - 1) : null
}
