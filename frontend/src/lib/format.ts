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

const parisParts = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Europe/Paris',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})

/** Décalage de Paris par rapport à UTC (minutes) à l'instant `utcMs`. */
function parisOffsetMinutes(utcMs: number): number {
  const p = Object.fromEntries(parisParts.formatToParts(new Date(utcMs)).map((x) => [x.type, x.value]))
  const wall = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second)
  return Math.round((wall - utcMs) / 60000)
}

/** « 2026-11-20 » + « 16:49 » (heure de Paris, comme sur les avis) → ISO avec fuseau. */
export function parisIso(day: string, time: string): string {
  const [y, m, d] = day.split('-').map(Number)
  const [hh, mm, ss = 0] = time.split(':').map(Number)
  const naive = Date.UTC(y, m - 1, d, hh, mm, ss)
  const offset = parisOffsetMinutes(naive - parisOffsetMinutes(naive) * 60000)
  const sign = offset >= 0 ? '+' : '-'
  const abs = Math.abs(offset)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${day}T${pad(hh)}:${pad(mm)}:${pad(ss)}${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`
}

/** Aujourd'hui à Paris, « YYYY-MM-DD ». */
export function parisToday(): string {
  const p = Object.fromEntries(parisParts.formatToParts(new Date()).map((x) => [x.type, x.value]))
  return `${p.year}-${p.month}-${p.day}`
}

const dateOnly = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' })

/** « 20 nov. 2026 » ; accepte « YYYY-MM-DD » ou un horodatage ISO. */
export function formatDate(iso: string): string {
  const d = iso.length === 10 ? new Date(`${iso}T12:00:00Z`) : new Date(iso)
  return dateOnly.format(d)
}

/** Nombre décimal de l'API (texte) à la française, sans arrondi forcé. */
export function frDecimal(text: string | null | undefined, maxDigits = 4): string {
  if (text === null || text === undefined) return '—'
  return new Intl.NumberFormat('fr-FR', { maximumFractionDigits: maxDigits }).format(Number(text))
}

/** Saisie française (« 1 175,40 ») → texte décimal pour l'API (« 1175.40 »). */
export function toDecimal(input: string): string {
  return input.replace(/[\s  ]/g, '').replace(',', '.')
}

/** Devise principale : les pence (GBp) se règlent en livres, etc. */
export function majorCurrency(currency: string | null): string {
  const minor: Record<string, string> = { GBp: 'GBP', GBX: 'GBP', ILA: 'ILS', ZAc: 'ZAR' }
  return currency ? (minor[currency] ?? currency) : 'EUR'
}

const MINOR_UNITS = new Set(['GBp', 'GBX', 'ILA', 'ZAc'])

/**
 * Cours dans sa devise de cotation (jamais converti) : « 171,70 € », « 75,50 $US »,
 * « 2 500 GBp ». Petits cours : jusqu'à 4 décimales (0,2255 €, 4,042 €).
 */
export function formatPrice(price: number | null, currency: string | null): string {
  if (price === null) return '—'
  const digits = { minimumFractionDigits: 2, maximumFractionDigits: price < 10 ? 4 : 2 }
  if (!currency || MINOR_UNITS.has(currency)) {
    return `${new Intl.NumberFormat('fr-FR', digits).format(price)}${currency ? ` ${currency}` : ''}`
  }
  try {
    return new Intl.NumberFormat('fr-FR', { style: 'currency', currency, ...digits }).format(price)
  } catch {
    return `${new Intl.NumberFormat('fr-FR', digits).format(price)} ${currency}`
  }
}

/** Pastille d'une ligne : « EL », « ASML », sinon les initiales du nom. */
export function badge(ticker: string | null, name: string): string {
  const base = ticker?.split('.')[0]?.replace(/[^A-Za-z0-9]/g, '')
  if (base) return base.slice(0, 4).toUpperCase()
  return name
    .split(/\s+/)
    .map((w) => w[0])
    .join('')
    .slice(0, 3)
    .toUpperCase()
}
