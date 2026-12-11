// Client de l'API locale. Le frontend ne parle qu'à elle (jamais directement aux sources de données).

import { NdjsonReader, type AiEvent } from './ai'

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
    throw new ApiError(response.status, await errorMessage(response, path))
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

/** Message lisible renvoyé par l'API (`detail`), sinon le code HTTP. */
async function errorMessage(response: Response, path: string): Promise<string> {
  try {
    const body = await response.json()
    if (typeof body.detail === 'string') return body.detail
    if (Array.isArray(body.detail) && body.detail[0]?.msg) {
      return `Champ ${body.detail[0].loc?.at(-1) ?? ''} : ${body.detail[0].msg}`
    }
  } catch {
    // pas de JSON
  }
  return `${response.status} sur ${path}`
}

const get = <T>(path: string) => request<T>(path)
const post = <T>(path: string, body?: unknown) =>
  request<T>(
    path,
    body === undefined
      ? { method: 'POST' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
  )
const patch = <T>(path: string, body: unknown) =>
  request<T>(path, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
const put = <T>(path: string, body: unknown) =>
  request<T>(path, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
const del = (path: string) => request<void>(path, { method: 'DELETE' })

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

// --- Référentiel, comptes, journal ------------------------------------------------------

export type InstrumentKind = 'STOCK' | 'ETF'

export interface SearchHit {
  instrument_id: number
  name: string
  isin: string | null
  kind: InstrumentKind
  ticker: string | null
  mic: string | null
  market: string | null
  currency: string | null
}

export interface OnlineCandidate {
  symbol: string
  name: string
  exchange: string
  exchange_label: string
  kind: InstrumentKind
}

export interface OnlineHit {
  candidate: OnlineCandidate
  isin: string | null
  instrument_id: number | null
}

export type AccountKind = 'PEA' | 'CTO'

export interface Account {
  id: number
  number: string
  kind: AccountKind
  label: string
}

export type TradeKind = 'OPENING' | 'BUY' | 'SELL'

export interface Trade {
  id: number
  account_id: number
  instrument_id: number
  instrument_name: string
  kind: TradeKind
  executed_at: string
  time_known: boolean
  /** false : ouverture saisie sans date (entre au cours du marché). */
  date_known: boolean
  quantity: DecimalText
  price: DecimalText
  currency: string
  fx_rate: DecimalText | null
  gross_eur: DecimalText
  fees_eur: DecimalText
  net_eur: DecimalText
  source: 'MANUAL' | 'FORTUNEO_PDF'
  source_ref: string | null
  note: string | null
}

export interface Written {
  trade: Trade
  warnings: string[]
}

export interface OpeningIn {
  account_id: number
  instrument_id: number
  quantity: string
  pru_eur: string
  opened_on?: string | null
  note?: string | null
}

export interface TradeIn {
  account_id: number
  instrument_id: number
  kind: 'BUY' | 'SELL'
  /** ISO avec fuseau. */
  executed_at: string
  quantity: string
  price: string
  fees_eur?: string
  fx_rate?: string | null
  net_eur?: string | null
  note?: string | null
}

// --- Import des avis --------------------------------------------------------------------

export type LineStatus = 'NEW' | 'DUPLICATE' | 'UNKNOWN_VALUE' | 'CHECK' | 'INVALID'

export interface ValueChoice {
  name: string
  ticker: string | null
  market: string | null
  instrument_id: number | null
  candidate: OnlineCandidate | null
}

export interface ImportLine {
  id: string
  file: string
  kind: 'BUY' | 'SELL' | 'TTF' | '?'
  account_number: string | null
  account_kind: AccountKind | null
  isin: string
  name: string
  trade_date: string
  executed_at: string | null
  reference: string | null
  venue: string | null
  quantity: DecimalText | null
  price: DecimalText | null
  currency: string | null
  fx_rate: DecimalText | null
  gross_eur: DecimalText | null
  fees_eur: DecimalText | null
  net_eur: DecimalText | null
  ttf_base_eur: DecimalText | null
  ttf_rate: DecimalText | null
  ttf_amount_eur: DecimalText | null
  status: LineStatus
  problems: string[]
  warnings: string[]
  value: ValueChoice | null
  candidates: ValueChoice[]
}

export interface ImportPreview {
  id: string
  files: { name: string; kind: 'OPERATIONS' | 'TTF' | 'UNKNOWN'; lines: number; problems: string[] }[]
  lines: ImportLine[]
  new_accounts: { number: string; kind: AccountKind }[]
}

export interface Decision {
  include: boolean
  force: boolean
  instrument_id: number | null
}

export interface ImportResult {
  trades: number
  ttfs: number
  accounts_created: string[]
  instruments_added: string[]
  lines: { id: string; outcome: 'IMPORTED' | 'SKIPPED' | 'ERROR'; messages: string[] }[]
}

// --- Poches -----------------------------------------------------------------------------

export interface PocketCard {
  id: number
  name: string
  instrument_ids: number[]
  /** Valeurs de la poche, dont `held` détenues. */
  count: number
  held: number
  value_eur: number
  /** Sur la période, achats et ventes neutralisés. */
  gain_eur: number
  /** Sur la période (ratio) ; null sans historique. */
  return_pct: number | null
  /** Performance cumulée (ratio), 60 points au plus. */
  spark: number[]
}

/** Valeur de la poche non détenue : suivie, ou vendue entièrement (`sold`). */
export interface WatchLine {
  instrument_id: number
  name: string
  listing_id: number | null
  ticker: string | null
  currency: string | null
  price: number | null
  price_as_of: string | null
  stale: boolean
  day_change_pct: number | null
  sold: boolean
}

export interface PocketDetail {
  id: number
  name: string
  instrument_ids: number[]
  /** Valeurs détenues de la poche (poids des lignes relatifs à la poche). */
  summary: PortfolioSummary
  /** Valeur de la poche / valeur du portefeuille. */
  portfolio_weight: number | null
  positions: PositionLine[]
  watch: WatchLine[]
}

export interface PocketIn {
  name: string
  instrument_ids: number[]
}

export interface Pocket extends PocketIn {
  id: number
}

// --- Analyse ----------------------------------------------------------------------------

/** Une valeur de la barre latérale de l'Analyse. */
export interface SidebarLine {
  instrument_id: number
  name: string
  ticker: string | null
  currency: string | null
  /** Devise de cotation ; null : aucun cours en cache. */
  price: number | null
  /** Ratio, en devise de cotation. */
  day_change_pct: number | null
  stale: boolean
  held: boolean
}

export interface Sidebar {
  /** Positions ouvertes, par valeur décroissante. */
  portfolio: SidebarLine[]
  /** De la plus récente à la plus ancienne. */
  recent: SidebarLine[]
}

export interface SheetQuote {
  /** Devise de cotation. */
  price: number
  previous_close: number | null
  change: number | null
  /** Ratio. */
  change_pct: number | null
  as_of: string
  /** Séance du cours (YYYY-MM-DD). */
  session: string
  stale: boolean
}

export interface SessionRange {
  day: string
  open: number
  high: number
  low: number
  volume: number | null
}

export interface Extreme {
  price: number
  day: string
}

/** Ma position sur la valeur (tous comptes), en euros. */
export interface SheetPosition {
  quantity: DecimalText
  pru_eur: DecimalText | null
  cost_eur: DecimalText
  value_eur: number
  has_price: boolean
  unrealized_eur: number
  unrealized_pct: number | null
  day_gain_eur: number
  day_return_pct: number | null
  /** Part du portefeuille (ratio). */
  weight: number
  incomplete: boolean
}

export interface Sheet {
  instrument_id: number
  name: string
  isin: string | null
  kind: InstrumentKind
  listing_id: number | null
  ticker: string | null
  mic: string | null
  market: string | null
  currency: string | null
  /** Cours tenus à jour par le rafraîchissement. */
  tracked: boolean
  /** null : aucun cours en cache (pas encore chargé, ou sans ticker). */
  quote: SheetQuote | null
  session: SessionRange | null
  high_52w: Extreme | null
  low_52w: Extreme | null
  avg_volume_3m: number | null
  volume_sessions: number
  /** null : non détenue. */
  position: SheetPosition | null
  realized_eur: DecimalText
  pockets: { id: number; name: string }[]
}

export interface SheetResponse {
  sheet: Sheet
  /** Échec de la dernière synchronisation pour ce ticker, sinon null. */
  price_error: string | null
}

/** Chandelier : `time` en secondes UTC (5 et 30 min) ou `YYYY-MM-DD`. */
export interface Candle {
  time: number | string
  open: number
  high: number
  low: number
  close: number
  volume: number | null
}

export type MaLength = 10 | 50 | 100 | 200

export interface StockChart {
  instrument_id: number
  period: Period
  interval: '5m' | '30m' | '1d' | '1wk'
  currency: string | null
  bars: Candle[]
  /** Vides avant 3 mois ; points absents tant que la moyenne n'existe pas. */
  averages: { length: MaLength; points: { time: number | string; value: number }[] }[]
  /** Moyennes en séances ou en semaines ; null : pas de moyennes sur cette période. */
  ma_unit: 'day' | 'week' | null
}

export type DrawingKind = 'TREND' | 'HLINE'

/** Tracé : instants en secondes UTC, prix en devise de cotation. */
export interface Drawing {
  id: number
  kind: DrawingKind
  t1: number | null
  p1: number
  t2: number | null
  p2: number | null
}

export type DrawingIn = Omit<Drawing, 'id'>

// --- Recherche avancée : santé financière (voir docs/recherche.md) ---

export type FundamentalsStatus = 'ok' | 'empty' | 'no_ticker' | 'unavailable'
export type FundamentalsProfile = 'industrial' | 'financial'
export type Leverage = 'net_cash' | 'low' | 'moderate' | 'high'

export interface FundamentalsRow {
  key: string
  /** Une valeur par exercice (même ordre que `years`) ; null : non fournie ou non calculable. */
  values: (number | null)[]
  /** Poste recalculé (dette nette, free cash-flow). */
  estimated: boolean[]
}

export interface Fundamentals {
  instrument_id: number
  name: string
  ticker: string | null
  status: FundamentalsStatus
  profile: FundamentalsProfile
  sector: string | null
  industry: string | null
  /** Devise des comptes (peut différer de celle de cotation). */
  currency: string | null
  source: string | null
  fetched_at: string | null
  /** Dernière tentative en échec : le cache est affiché. */
  error: string | null
  years: { period_end: string; label: string }[]
  /** Montants bruts dans la devise des comptes. */
  amounts: FundamentalsRow[]
  /** Ratios (fractions : 0.2 = 20 %), sauf `net_debt_to_ebitda` (en fois) et `eps` (devise). */
  ratios: FundamentalsRow[]
  leverage: (Leverage | null)[]
  revenue_cagr: { value: number; years: number; first: string; last: string } | null
  not_applicable: string[]
  /**
   * Valorisation au cours de clôture de chaque exercice : capitalisation et valeur
   * d'entreprise (montants), PER, VE/EBITDA, P/B (en fois), rendements (fractions).
   */
  valuation: FundamentalsRow[]
  /** Mêmes lignes au dernier cours, avec les comptes du dernier exercice. */
  valuation_current: Record<string, number | null>
  /** Cours utilisé pour « Actuel » ; null : aucun cours en cache. */
  market: FundamentalsMarket | null
}

export interface FundamentalsMarket {
  /** Devise de cotation. */
  price: number
  price_currency: string | null
  as_of: string
  /** Cours converti dans la devise des comptes. */
  converted: boolean
  /** Valorisation impossible ou approximative : pourquoi. */
  note: string | null
}

// --- Recherche avancée : annonces (voir docs/annonces.md) ---

export type AnnouncementCategory = 'RESULTS' | 'RELEASE' | 'PRESS' | 'SECURITY' | 'INSIDER'

export interface InsiderSummary {
  person: string | null
  kind: 'buy' | 'sell' | 'mixed' | 'other'
  /** Libellés de la déclaration (« Acquisition », « Acquisition d’actions de performance »…). */
  natures: string[]
  volume: number | null
  /** Prix × volume des transactions à prix positif. */
  amount: number | null
  average_price: number | null
  currency: string | null
  first_date: string | null
  last_date: string | null
  instrument: string | null
}

export interface Announcement {
  id: number
  category: AnnouncementCategory
  published_at: string
  title: string
  subtype: string | null
  publisher: string | null
  url: string | null
  /** Version anglaise d'un dépôt réglementé. */
  alt_url: string | null
  language: string | null
  source: string
  /** Déclaration de dirigeant dont le document n'est pas encore lu. */
  pending: boolean
  insider: InsiderSummary | null
}

export interface NewsSourceStatus {
  key: string
  label: string
  active: boolean
  fetched_at: string | null
  error: string | null
  note: string | null
}

export interface Announcements {
  instrument_id: number
  name: string
  window_days: number
  counts: Record<'ALL' | AnnouncementCategory, number>
  items: Announcement[]
  sources: NewsSourceStatus[]
  press_name: string
  press_name_default: string
  amf_issuer: string | null
}

// --- Recherche avancée : analyse IA (voir docs/ia.md) ---

export interface AiSummary {
  content: string
  created_at: string
  model: string
  /** Comptes ou annonces ont changé depuis la synthèse. */
  stale: boolean
}

export interface AiState {
  provider: string
  model: string
  reachable: boolean
  model_ready: boolean
  /** Quoi faire si le modèle n'est pas prêt. */
  detail: string | null
  summary: AiSummary | null
}

/** Lit un flux NDJSON (POST) et appelle `onEvent` pour chaque événement. */
async function stream(
  path: string,
  body: unknown,
  onEvent: (event: AiEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await fetch(`/api${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body ?? {}),
    signal,
  })
  if (!response.ok || !response.body) {
    throw new ApiError(response.status, await errorMessage(response, path))
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  const lines = new NdjsonReader()
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    for (const event of lines.push(decoder.decode(value, { stream: true }))) onEvent(event as AiEvent)
  }
  for (const event of lines.flush()) onEvent(event as AiEvent)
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
  sparklines: (range: 'day' | 'month', instrumentIds?: number[]) =>
    get<Record<string, number[]>>(
      `/portfolio/sparklines?range=${range}${instrumentIds ? `&instrument_ids=${instrumentIds.join(',')}` : ''}`,
    ),
  bars: (listingId: number, interval: BarInterval, start?: string) =>
    get<Bars>(
      `/listings/${listingId}/bars?interval=${interval}${start ? `&start=${start}` : ''}`,
    ),
  searchInstruments: (q: string) =>
    get<SearchHit[]>(`/instruments/search?q=${encodeURIComponent(q)}&limit=8`),
  instrument: (id: number) => get<SearchHit>(`/instruments/${id}`),
  searchOnline: (q: string) =>
    get<OnlineHit[]>(`/instruments/search/online?q=${encodeURIComponent(q)}`),
  addFromOnline: (hit: OnlineHit) =>
    post<SearchHit>('/instruments/from-online', { ...hit.candidate, isin: hit.isin }),
  accounts: () => get<Account[]>('/accounts'),
  createAccount: (body: { number: string; kind: AccountKind; label?: string }) =>
    post<Account>('/accounts', body),
  transactions: () => get<Trade[]>('/transactions'),
  createOpening: (body: OpeningIn) => post<Written>('/transactions/opening', body),
  createTrade: (body: TradeIn) => post<Written>('/transactions', body),
  updateNote: (id: number, note: string | null) => patch<Trade>(`/transactions/${id}`, { note }),
  deleteTrade: (id: number) => del(`/transactions/${id}`),
  importPreview: (files: { name: string; content_base64: string }[]) =>
    post<ImportPreview>('/imports/preview', { files }),
  importCommit: (previewId: string, decisions: Record<string, Decision>) =>
    post<ImportResult>(`/imports/${previewId}/commit`, { decisions }),
  pockets: (period: Period) => get<PocketCard[]>(`/pockets?period=${period}`),
  /** Liste légère (id, nom), sans calcul : saisie manuelle. */
  pocketNames: () => get<{ id: number; name: string }[]>('/pocket-names'),
  pocket: (id: number) => get<PocketDetail>(`/pockets/${id}`),
  createPocket: (body: PocketIn) => post<Pocket>('/pockets', body),
  updatePocket: (id: number, body: PocketIn) => put<Pocket>(`/pockets/${id}`, body),
  deletePocket: (id: number) => del(`/pockets/${id}`),
  addPocketMember: (id: number, instrumentId: number) =>
    post<void>(`/pockets/${id}/members`, { instrument_id: instrumentId }),
  sheet: (instrumentId: number) => get<SheetResponse>(`/analysis/instruments/${instrumentId}`),
  chart: (instrumentId: number, period: Period) =>
    get<StockChart>(`/analysis/instruments/${instrumentId}/chart?period=${period}`),
  drawings: (instrumentId: number) =>
    get<Drawing[]>(`/analysis/instruments/${instrumentId}/drawings`),
  addDrawing: (instrumentId: number, body: DrawingIn) =>
    post<Drawing>(`/analysis/instruments/${instrumentId}/drawings`, body),
  deleteDrawing: (id: number) => del(`/analysis/drawings/${id}`),
  clearDrawings: (instrumentId: number) => del(`/analysis/instruments/${instrumentId}/drawings`),
  fundamentals: (instrumentId: number) =>
    get<Fundamentals>(`/research/instruments/${instrumentId}/fundamentals`),
  refreshFundamentals: (instrumentId: number) =>
    post<Fundamentals>(`/research/instruments/${instrumentId}/fundamentals/refresh`),
  announcements: (instrumentId: number) =>
    get<Announcements>(`/research/instruments/${instrumentId}/announcements`),
  refreshAnnouncements: (instrumentId: number) =>
    post<Announcements>(`/research/instruments/${instrumentId}/announcements/refresh`),
  setPressName: (instrumentId: number, name: string | null) =>
    put<Announcements>(`/research/instruments/${instrumentId}/press-name`, { name }),
  aiState: (instrumentId: number) => get<AiState>(`/research/instruments/${instrumentId}/ai`),
  aiDossier: async (instrumentId: number): Promise<string> => {
    const path = `/research/instruments/${instrumentId}/ai/dossier`
    const response = await fetch(`/api${path}`)
    if (!response.ok) throw new ApiError(response.status, await errorMessage(response, path))
    return response.text()
  },
  aiSummary: (instrumentId: number, onEvent: (e: AiEvent) => void, signal: AbortSignal) =>
    stream(`/research/instruments/${instrumentId}/ai/summary`, {}, onEvent, signal),
  aiChat: (
    instrumentId: number,
    messages: { role: 'user' | 'assistant'; content: string }[],
    onEvent: (e: AiEvent) => void,
    signal: AbortSignal,
  ) => stream(`/research/instruments/${instrumentId}/ai/chat`, { messages }, onEvent, signal),
  analysisSidebar: () => get<Sidebar>('/analysis/sidebar'),
  recordView: (instrumentId: number) =>
    post<void>('/analysis/recent', { instrument_id: instrumentId }),
  clearRecent: () => del('/analysis/recent'),
}
