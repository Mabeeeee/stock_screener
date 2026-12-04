// Formatage des nombres à la française (1 234,56 €, +2,15 %).

const MINUS = '−' // vrai signe moins, plus lisible que le tiret

const n0 = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const n2 = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const n1 = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

const sign = (x: number) => (x >= 0 ? '+' : MINUS)

export const fmt = {
  /** 1 234,56 € */
  eur2: (x: number) => `${n2.format(x)} €`,
  /** 1 235 € */
  eur0: (x: number) => `${n0.format(x)} €`,
  /** 1 234 */
  int: (x: number) => n0.format(x),
  /** +1 234 € — variation en euros, x en euros */
  signedEur: (x: number) => `${sign(x)}${n0.format(Math.abs(x))} €`,
  /** +2,15 % — x est un ratio (0.0215) */
  signedPct: (x: number) => `${sign(x)}${n2.format(Math.abs(x * 100))} %`,
  /** 12,3 % — x est un ratio, sans signe (poids) */
  pct1: (x: number) => `${n1.format(x * 100)} %`,
}

export type Tone = 'up' | 'down' | 'neutral'

export function toneOf(x: number): Tone {
  return x >= 0 ? 'up' : 'down'
}

const dateTime = new Intl.DateTimeFormat('fr-FR', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

/** « 2 déc. 2026, 17:35 » */
export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso))
}
