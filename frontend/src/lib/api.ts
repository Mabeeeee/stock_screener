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

export const api = {
  status: () => get<Status>('/status'),
  pricesStatus: () => get<RefreshState>('/prices/status'),
  refreshPrices: () => post<RefreshState>('/prices/refresh'),
  quotes: (instrumentIds: number[]) =>
    get<Quote[]>(`/quotes?instrument_ids=${instrumentIds.join(',')}`),
  bars: (listingId: number, interval: BarInterval, start?: string) =>
    get<Bars>(
      `/listings/${listingId}/bars?interval=${interval}${start ? `&start=${start}` : ''}`,
    ),
}
