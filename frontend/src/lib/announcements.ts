// Annonces de la Recherche avancée : filtres, regroupement par mois, mise en forme
// (fonctions pures, testées). Le classement est fait par le backend. Voir docs/annonces.md.

import type { Announcement, AnnouncementCategory, Announcements, InsiderSummary } from './api'
import type { Tone } from './format'
import { compactAmount, currencySymbol } from './research'

export type AnnouncementFilter = 'ALL' | AnnouncementCategory

export const CATEGORY_LABELS: Record<AnnouncementCategory, string> = {
  RESULTS: 'Résultats',
  RELEASE: 'Communiqué',
  PRESS: 'Presse',
  SECURITY: 'Vie du titre',
  INSIDER: 'Dirigeants',
}

const FILTER_LABELS: Record<AnnouncementFilter, string> = {
  ALL: 'Tout',
  RESULTS: 'Résultats',
  RELEASE: 'Communiqués',
  PRESS: 'Presse',
  SECURITY: 'Vie du titre',
  INSIDER: 'Dirigeants',
}

const FILTER_ORDER: AnnouncementFilter[] = ['ALL', 'RESULTS', 'RELEASE', 'PRESS', 'SECURITY', 'INSIDER']

/** Options du filtre, avec le nombre d'annonces : « Presse (46) ». */
export function filterOptions(data: Announcements): { value: AnnouncementFilter; label: string }[] {
  return FILTER_ORDER.map((f) => ({ value: f, label: `${FILTER_LABELS[f]} (${data.counts[f] ?? 0})` }))
}

export function applyFilter(items: Announcement[], filter: AnnouncementFilter): Announcement[] {
  return filter === 'ALL' ? items : items.filter((i) => i.category === filter)
}

/** Annonces affichées par page. */
export const PAGE_SIZE = 10

/** Page `page` (à partir de 1, ramenée dans les bornes) d'une liste. */
export function paginate<T>(
  items: T[],
  page: number,
  size = PAGE_SIZE,
): { items: T[]; page: number; pages: number } {
  const pages = Math.max(1, Math.ceil(items.length / size))
  const current = Math.min(Math.max(1, Math.floor(page) || 1), pages)
  return { items: items.slice((current - 1) * size, current * size), page: current, pages }
}

const parisMonth = new Intl.DateTimeFormat('fr-FR', { timeZone: 'Europe/Paris', month: 'long', year: 'numeric' })
const parisKey = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit' })
const parisDay = new Intl.DateTimeFormat('fr-FR', { timeZone: 'Europe/Paris', day: 'numeric', month: 'short' })
const parisTime = new Intl.DateTimeFormat('fr-FR', { timeZone: 'Europe/Paris', hour: '2-digit', minute: '2-digit' })

const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** Groupes par mois (heure de Paris), dans l'ordre des annonces (les plus récentes d'abord). */
export function groupByMonth(items: Announcement[]): { key: string; label: string; items: Announcement[] }[] {
  const groups: { key: string; label: string; items: Announcement[] }[] = []
  for (const item of items) {
    const date = new Date(item.published_at)
    const key = parisKey.format(date)
    let group = groups.at(-1)
    if (!group || group.key !== key) {
      group = { key, label: capitalize(parisMonth.format(date)), items: [] }
      groups.push(group)
    }
    group.items.push(item)
  }
  return groups
}

/** « 18 nov. » et « 17:45 » à l'heure de Paris. */
export function dayAndTime(iso: string): { day: string; time: string } {
  const date = new Date(iso)
  return { day: parisDay.format(date), time: parisTime.format(date) }
}

const n0 = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const n2 = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const KIND_LABELS: Record<InsiderSummary['kind'], string> = {
  buy: 'Achat',
  sell: 'Vente',
  mixed: 'Achats et ventes',
  other: '',
}

/** Ligne d'une déclaration : « Achat · 233 674 actions · 21,4 M€ (cours moyen 91,48 €) ». */
export function insiderLine(s: InsiderSummary): string {
  const what = KIND_LABELS[s.kind] || s.natures.join(', ') || 'Opération'
  const unit = !s.instrument || /^actions?$/i.test(s.instrument) ? 'actions' : `titres (${s.instrument.toLowerCase()})`
  const parts = [what]
  if (s.volume !== null) parts.push(`${n0.format(s.volume)} ${unit}`)
  if (s.amount !== null) {
    const avg =
      s.average_price !== null ? ` (cours moyen ${n2.format(s.average_price)} ${currencySymbol(s.currency)})`.replace(' )', ')') : ''
    parts.push(`${compactAmount(s.amount, s.currency)}${avg}`)
  }
  return parts.join(' · ')
}

export function insiderTone(s: InsiderSummary | null): Tone {
  if (s?.kind === 'buy') return 'up'
  if (s?.kind === 'sell') return 'down'
  return 'neutral'
}
