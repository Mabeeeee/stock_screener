// Courbe de performance : conversion des points de l'API, libellés à l'heure de Paris.
// Fonctions pures (sans Lightweight Charts) : testées par Vitest (perf.test.ts).
import type { BusinessDay, Time } from 'lightweight-charts'
import type { Performance, PerfPoint, Period } from './api'
import { fmt } from './format'

export type Unit = 'pct' | 'eur'

export const PERIODS: { id: Period; label: string; long: string }[] = [
  { id: '1D', label: 'Jour', long: "aujourd'hui" },
  { id: '1W', label: 'Semaine', long: '1 semaine' },
  { id: '1M', label: '1 mois', long: '1 mois' },
  { id: '3M', label: '3 mois', long: '3 mois' },
  { id: '6M', label: '6 mois', long: '6 mois' },
  { id: 'YTD', label: 'YTD', long: 'depuis le 1er janv.' },
  { id: '3Y', label: '3 ans', long: '3 ans' },
  { id: '5Y', label: '5 ans', long: '5 ans' },
]

/** Valeur tracée : performance en % (pondérée par le temps) ou gain cumulé en €. */
export function plotted(point: PerfPoint, unit: Unit): number {
  return unit === 'pct' ? point.return_pct * 100 : point.gain_eur
}

/** Variation de la période, dans l'unité choisie. */
export function periodChange(perf: Performance, unit: Unit): string {
  return unit === 'pct' ? fmt.signedPct(perf.return_pct) : fmt.signedEur(perf.gain_eur)
}

const n1 = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const n0 = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const MINUS = '−'

/** Graduation de l'axe vertical : « +2,5 % », « −1 200 € », « 0 % ». */
export function axisLabel(value: number, unit: Unit): string {
  const sign = value > 0 ? '+' : value < 0 ? MINUS : ''
  const abs = Math.abs(value)
  return unit === 'pct' ? `${sign}${n1.format(abs)} %` : `${sign}${n0.format(abs)} €`
}

// --- Temps : l'API donne des secondes UTC (Jour, Semaine) ou des dates « YYYY-MM-DD ». ---

const PARIS = 'Europe/Paris'
const hm = new Intl.DateTimeFormat('fr-FR', { timeZone: PARIS, hour: '2-digit', minute: '2-digit' })
const dayMonth = new Intl.DateTimeFormat('fr-FR', { timeZone: PARIS, day: 'numeric', month: 'short' })
const month = new Intl.DateTimeFormat('fr-FR', { timeZone: PARIS, month: 'short' })
const monthYear = new Intl.DateTimeFormat('fr-FR', { timeZone: PARIS, month: 'short', year: 'numeric' })
const year = new Intl.DateTimeFormat('fr-FR', { timeZone: PARIS, year: 'numeric' })
const fullDay = new Intl.DateTimeFormat('fr-FR', {
  timeZone: PARIS,
  weekday: 'short',
  day: 'numeric',
  month: 'short',
  year: 'numeric',
})
const fullDayTime = new Intl.DateTimeFormat('fr-FR', {
  timeZone: PARIS,
  weekday: 'short',
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
})

/** Temps de Lightweight Charts, ou secondes UTC brutes de l'API. */
export type ChartTime = Time | number

function isBusinessDay(time: ChartTime): time is BusinessDay {
  return typeof time === 'object'
}

/** Instant d'un point. Une date seule est prise à midi UTC (même jour à Paris). */
export function toDate(time: ChartTime): Date {
  if (typeof time === 'number') return new Date(time * 1000)
  if (isBusinessDay(time)) return new Date(Date.UTC(time.year, time.month - 1, time.day, 12))
  return new Date(`${time}T12:00:00Z`)
}

/** Lightweight Charts : TickMarkType (Year 0, Month 1, DayOfMonth 2, Time 3, TimeWithSeconds 4). */
export function tickLabel(time: ChartTime, tickMarkType: number): string {
  const date = toDate(time)
  // Intraday (Jour, Semaine) : un changement de jour, de mois ou d'année s'écrit « 1 déc. »
  if (typeof time === 'number' && tickMarkType <= 2) return dayMonth.format(date)
  switch (tickMarkType) {
    case 0:
      return year.format(date)
    case 1:
      return month.format(date).replace('.', '') === 'janv'
        ? monthYear.format(date)
        : month.format(date)
    case 2:
      return dayMonth.format(date)
    default:
      return hm.format(date)
  }
}

/** Libellé du point survolé : « ven. 4 déc., 15:35 » (intraday) ou « ven. 4 déc. 2026 ». */
export function pointLabel(time: ChartTime): string {
  return typeof time === 'number' ? fullDayTime.format(toDate(time)) : fullDay.format(toDate(time))
}

function parisDay(date: Date): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: PARIS }).format(date)
}

/**
 * Titre de la période « Jour » : la séance affichée n'est pas forcément celle d'aujourd'hui
 * (soir, week-end, jour férié).
 */
export function dayTitle(points: PerfPoint[], now: Date = new Date()): string {
  const last = points.at(-1)
  if (!last || typeof last.time !== 'number') return "aujourd'hui"
  const session = toDate(last.time)
  if (parisDay(session) === parisDay(now)) return "aujourd'hui"
  const label = new Intl.DateTimeFormat('fr-FR', {
    timeZone: PARIS,
    weekday: 'long',
    day: 'numeric',
    month: 'short',
  }).format(session)
  return `séance du ${label}`
}

export function periodLong(period: Period, perf: Performance | null): string {
  if (period === '1D' && perf) return dayTitle(perf.points)
  return PERIODS.find((p) => p.id === period)?.long ?? period
}
