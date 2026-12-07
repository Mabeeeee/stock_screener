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

// --- Graphique : temps, index des barres, géométrie des tracés -----------------------------

/** Outil actif sur le graphique. */
export type ChartTool = 'none' | 'trend' | 'hline' | 'erase'

/** Temps d'une barre en secondes UTC : une date seule est à minuit UTC (convention des barres). */
export function toSeconds(time: number | string): number {
  return typeof time === 'number' ? time : Date.parse(`${time}T00:00:00Z`) / 1000
}

/**
 * Position (index logique, fractionnaire) d'un instant parmi les barres affichées (`times`,
 * secondes UTC triées). Entre deux barres : interpolation. Avant la première ou après la
 * dernière : prolongée à l'espacement des deux barres du bord. Un tracé fait en quotidien se
 * place ainsi en hebdomadaire, en 30 min ou hors de l'écran.
 */
export function timeToLogical(t: number, times: number[]): number | null {
  const n = times.length
  if (n === 0) return null
  if (n === 1) return t === times[0] ? 0 : null
  if (t <= times[0]) return (t - times[0]) / (times[1] - times[0])
  if (t >= times[n - 1]) return n - 1 + (t - times[n - 1]) / (times[n - 1] - times[n - 2])
  let lo = 0
  let hi = n - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (times[mid] <= t) lo = mid
    else hi = mid
  }
  return lo + (t - times[lo]) / (times[hi] - times[lo])
}

/** Inverse de `timeToLogical` : instant (secondes UTC, arrondi) d'un index logique. */
export function logicalToTime(logical: number, times: number[]): number | null {
  const n = times.length
  if (n < 2) return n === 1 ? times[0] : null
  const i = Math.min(Math.max(Math.floor(logical), 0), n - 2)
  return Math.round(times[i] + (logical - i) * (times[i + 1] - times[i]))
}

/** Distance (px) d'un point au segment [a, b] : pour effacer le tracé cliqué. */
export function distanceToSegment(
  p: { x: number; y: number },
  a: { x: number; y: number },
  b: { x: number; y: number },
): number {
  const dx = b.x - a.x
  const dy = b.y - a.y
  const len2 = dx * dx + dy * dy
  const k = len2 === 0 ? 0 : Math.min(1, Math.max(0, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2))
  return Math.hypot(p.x - (a.x + k * dx), p.y - (a.y + k * dy))
}

/** Variation d'une barre par rapport à la clôture précédente (ratio), ou à son ouverture. */
export function barChange(
  bars: { open: number; close: number }[],
  index: number,
): number | null {
  const bar = bars[index]
  if (!bar) return null
  const base = index > 0 ? bars[index - 1].close : bar.open
  return base ? bar.close / base - 1 : null
}
