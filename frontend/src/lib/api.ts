// Client de l'API locale. Le frontend ne parle qu'à elle (jamais directement aux sources de données).

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init)
  if (!response.ok) {
    throw new ApiError(response.status, `${response.status} sur ${path}`)
  }
  return (await response.json()) as T
}

const get = <T>(path: string) => request<T>(path)
const post = <T>(path: string) => request<T>(path, { method: 'POST' })

export interface Status {
  version: string
  quotes_as_of: string | null
  data_source: string
  /** Synchronisation des cours demandée ou en cours. */
  prices_refreshing: boolean
  /** Dernière synchronisation en échec (hors ligne…), sinon null. */
  prices_error: string | null
}

export interface RefreshState {
  pending: boolean
  running: boolean
  last_started_at: string | null
  last_success_at: string | null
  last_error: string | null
  failures: Record<string, string>
  next_run_at: string | null
  open_markets: string[]
}

export interface Quote {
  instrument_id: number
  listing_id: number | null
  ticker: string | null
  currency: string | null
  price: number | null
  previous_close: number | null
  change: number | null
  /** Ratio : 0.0215 pour +2,15 %. */
  change_pct: number | null
  as_of: string | null
  stale: boolean
}

export type BarInterval = '5m' | '1d' | '1wk'

/** Format de Lightweight Charts : `time` en secondes UTC (5 min) ou `YYYY-MM-DD`. */
export interface PriceBar {
  time: number | string
  open: number
  high: number
  low: number
  close: number
  volume: number | null
}

export interface Bars {
  listing_id: number
  ticker: string | null
  currency: string
  interval: BarInterval
  bars: PriceBar[]
}

/** Montant exact (Decimal) transmis en texte : « 1054.28 ». */
export type DecimalText = string

export interface PositionLine {
  instrument_id: number
  name: string
  listing_id: number | null
  ticker: string | null
  currency: string | null
  quantity: DecimalText
  pru_eur: DecimalText | null
  cost_eur: DecimalText
  /** Dernier cours, en devise de cotation (jamais converti). */
  price: number | null
  price_as_of: string | null
  stale: boolean
  /** Sinon : valorisée à son coût de revient. */
  has_price: boolean
  value_eur: number
  /** Ratio de la valeur totale. */
  weight: number
  unrealized_eur: number
  unrealized_pct: number | null
  day_gain_eur: number
  day_return_pct: number | null
  /** Historique de transactions incomplet (vente de plus de titres que détenus). */
  incomplete: boolean
  anomalies: string[]
}

export interface PortfolioSummary {
  value_eur: number
  cost_eur: DecimalText
  unrealized_eur: number
  unrealized_pct: number | null
  day_gain_eur: number
  day_return_pct: number
  realized_eur: DecimalText
  positions: number
  missing_prices: number
  stale_prices: number
  incomplete: number
}

export interface Portfolio {
  summary: PortfolioSummary
  positions: PositionLine[]
}

export type Period = '1D' | '1W' | '1M' | '3M' | '6M' | 'YTD' | '3Y' | '5Y'

export interface PerfPoint {
  /** Secondes UTC (Jour, Semaine) ou YYYY-MM-DD : format de Lightweight Charts. */
  time: number | string
  value_eur: number
  /** Gain cumulé depuis le début de la période, achats et ventes neutralisés. */
  gain_eur: number
  /** Performance cumulée (ratio), pondérée par le temps. */
  return_pct: number
}

export interface Performance {
  period: Period
  start_value_eur: number
  end_value_eur: number
  gain_eur: number
  return_pct: number
  points: PerfPoint[]
}

export const api = {
  status: () => get<Status>('/status'),
  pricesStatus: () => get<RefreshState>('/prices/status'),
  refreshPrices: () => post<RefreshState>('/prices/refresh'),
  quotes: (instrumentIds: number[]) =>
    get<Quote[]>(`/quotes?instrument_ids=${instrumentIds.join(',')}`),
  portfolio: () => get<Portfolio>('/portfolio'),
  performance: (period: Period, instrumentIds?: number[]) =>
    get<Performance>(
      `/portfolio/performance?period=${period}${instrumentIds ? `&instrument_ids=${instrumentIds.join(',')}` : ''}`,
    ),
  /** Cours (devise de cotation) des positions ouvertes, par instrument_id. */
  sparklines: (range: 'day' | 'month') =>
    get<Record<string, number[]>>(`/portfolio/sparklines?range=${range}`),
  bars: (listingId: number, interval: BarInterval, start?: string) =>
    get<Bars>(
      `/listings/${listingId}/bars?interval=${interval}${start ? `&start=${start}` : ''}`,
    ),
}
