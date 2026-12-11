// Recherche avancée : libellés et formats de la santé financière (fonctions pures, testées).
// Les chiffres (ratios, croissances, levier) sont calculés par le backend : ici, on ne fait
// que les mettre en forme. Voir docs/recherche.md.

import type { Fundamentals, FundamentalsProfile, Leverage } from './api'
import type { Tone } from './format'

const MINUS = '−'
const n1 = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const n2 = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const SYMBOLS: Record<string, string> = { EUR: '€', USD: '$', GBP: '£', CHF: 'CHF', JPY: '¥' }

/** Symbole court de la devise des comptes : € pour EUR, sinon le code. */
export function currencySymbol(currency: string | null): string {
  if (!currency) return ''
  return SYMBOLS[currency] ?? currency
}

const signed = (x: number, body: string) => (x < 0 ? `${MINUS}${body}` : body)

/** Montant compact : « 80,8 Md€ », « 592,3 M€ », « −220,0 M€ », « 45,0 k€ ». */
export function compactAmount(x: number | null, currency: string | null): string {
  if (x === null) return '—'
  const sym = currencySymbol(currency)
  const a = Math.abs(x)
  const [div, unit] = a >= 1e9 ? [1e9, 'Md'] : a >= 1e6 ? [1e6, 'M'] : a >= 1e3 ? [1e3, 'k'] : [1, '']
  // « 80,8 Md€ », mais « 80,8 Md CHF » quand la devise est un code
  const suffix = sym.length > 1 ? [unit, sym].filter(Boolean).join(' ') : `${unit}${sym}`
  return signed(x, `${n1.format(a / div)} ${suffix}`.trim())
}

/** Pourcentage à une décimale, signe moins typographique : « 18,8 % », « −37,1 % ». */
export function pct(x: number): string {
  return signed(x, `${n1.format(Math.abs(x) * 100)} %`)
}

/** Variation : « +25,0 % », « −8,9 % ». */
export function signedPct(x: number): string {
  return x >= 0 ? `+${pct(x)}` : pct(x)
}

/** Multiple : « 1,5× », « −0,6× » (trésorerie nette). */
export function multiple(x: number): string {
  return signed(x, `${n1.format(Math.abs(x))}×`)
}

/** Montant par action : « 10,47 € », « −6,16 € ». */
export function perShare(x: number, currency: string | null): string {
  return signed(x, `${n2.format(Math.abs(x))} ${currencySymbol(currency)}`.trim())
}

interface Meta {
  label: string
  /** Libellé pour une banque ou un assureur, si différent. */
  financial?: string
  help: string
}

/** Libellé et explication de chaque ligne (postes et ratios). */
export const META: Record<string, Meta> = {
  revenue: {
    label: "Chiffre d'affaires",
    financial: 'Revenus',
    help: "Chiffre d'affaires de l'exercice. Pour une banque ou un assureur : revenus totaux selon Yahoo (souvent plus larges que le PNB publié).",
  },
  ebitda: {
    label: 'EBITDA',
    help: 'Résultat avant intérêts, impôts, dépréciations et amortissements, hors éléments exceptionnels (« EBITDA normalisé » de Yahoo).',
  },
  ebit: { label: 'Résultat opérationnel', help: 'EBIT : résultat avant intérêts et impôts.' },
  net_income: { label: 'Résultat net', help: 'Résultat net part du groupe (hors minoritaires).' },
  operating_cash_flow: {
    label: "Flux de trésorerie d'exploitation",
    help: "Trésorerie générée par l'activité, après impôts et variation du besoin en fonds de roulement.",
  },
  capex: { label: 'Investissements', help: 'Investissements corporels et incorporels (capex).' },
  free_cash_flow: {
    label: 'Free cash-flow',
    help: "Flux d'exploitation moins investissements. Avant remboursement des loyers (IFRS 16) : souvent un peu plus élevé que celui publié par la société.",
  },
  net_debt: {
    label: 'Dette nette',
    help: 'Dette financière hors loyers moins la trésorerie. Négative : la société a plus de trésorerie que de dette.',
  },
  total_debt: { label: 'Dette brute', help: 'Dette financière brute, dettes de loyers (IFRS 16) comprises.' },
  leases: { label: 'dont loyers (IFRS 16)', help: 'Dettes de loyers, exclues de la dette nette.' },
  cash: { label: 'Trésorerie', help: 'Trésorerie, équivalents et placements à court terme.' },
  equity: { label: 'Capitaux propres', financial: 'Fonds propres', help: 'Capitaux propres part du groupe.' },
  total_assets: { label: 'Total de bilan', help: 'Total des actifs.' },
  net_interest_income: {
    label: "Marge nette d'intérêts",
    help: 'Intérêts reçus sur les crédits moins intérêts versés sur les dépôts et la dette.',
  },
  dividends_paid: {
    label: 'Dividendes versés',
    help: "Dividendes payés aux actionnaires pendant l'exercice (souvent ceux de l'exercice précédent).",
  },
  revenue_growth: {
    label: 'Croissance du CA',
    financial: 'Croissance des revenus',
    help: "Variation par rapport à l'exercice précédent.",
  },
  ebitda_margin: { label: "Marge d'EBITDA", help: 'EBITDA / chiffre d’affaires.' },
  ebit_margin: { label: 'Marge opérationnelle', help: 'Résultat opérationnel / chiffre d’affaires.' },
  net_margin: { label: 'Marge nette', help: 'Résultat net / chiffre d’affaires (ou revenus).' },
  net_debt_to_ebitda: {
    label: 'Dette nette / EBITDA',
    help: "Années d'EBITDA pour rembourser la dette nette. Moins de 2× : confortable ; 2 à 3,5× : à surveiller ; plus de 3,5× : tendu. Négatif : trésorerie nette.",
  },
  fcf_conversion: {
    label: 'FCF / résultat net',
    help: 'Part du bénéfice qui devient de la trésorerie disponible. Proche ou au-dessus de 100 % : bénéfices de bonne qualité.',
  },
  capex_to_revenue: { label: 'Investissements / CA', help: 'Intensité capitalistique de l’activité.' },
  roe: { label: 'ROE', help: 'Rentabilité des capitaux propres : résultat net / capitaux propres.' },
  equity_to_assets: {
    label: 'Fonds propres / total de bilan',
    help: 'Solidité du bilan (proche du ratio de levier bancaire). Les ratios réglementaires (CET1) ne sont pas fournis par la source.',
  },
  eps: { label: 'Bénéfice par action', help: 'Résultat net / nombre d’actions en circulation.' },
  payout: {
    label: 'Dividendes versés / RN',
    help: "Dividendes payés dans l'exercice rapportés à son résultat net (approximation du taux de distribution).",
  },
  market_cap: {
    label: 'Capitalisation',
    help: "Cours × nombre d'actions, au cours de clôture de l'exercice (Actuel : dernier cours, actions du dernier exercice).",
  },
  enterprise_value: {
    label: "Valeur d'entreprise",
    help: "Capitalisation + dette nette : ce que coûterait le rachat de toute l'entreprise, dette comprise.",
  },
  per: {
    label: 'PER',
    help: "Capitalisation / résultat net (cours / bénéfice par action) : nombre d'années de bénéfices payées par le cours. n.s. en cas de perte.",
  },
  ev_to_ebitda: {
    label: 'VE / EBITDA',
    help: "Valeur d'entreprise / EBITDA : la valorisation dette comprise, rapportée à la rentabilité opérationnelle.",
  },
  fcf_yield: {
    label: 'Rendement FCF',
    help: 'Free cash-flow / capitalisation : la trésorerie disponible générée pour 100 € de capitalisation.',
  },
  price_to_book: {
    label: 'Cours / actif net',
    help: 'Capitalisation / capitaux propres (P/B). Sous 1× : la Bourse valorise la société moins que ses fonds propres comptables.',
  },
  dividend_yield: {
    label: 'Rendement du dividende',
    help: "Dividendes versés dans l'exercice / capitalisation.",
  },
}

/** Lignes de valorisation exprimées en montant (les autres sont des multiples ou des %). */
export const VALUATION_AMOUNTS = new Set(['market_cap', 'enterprise_value'])
const MULTIPLES = new Set(['net_debt_to_ebitda', 'per', 'ev_to_ebitda', 'price_to_book'])

export function labelOf(key: string, profile: FundamentalsProfile): string {
  const meta = META[key]
  if (!meta) return key
  return profile === 'financial' && meta.financial ? meta.financial : meta.label
}

/** Mise en forme d'un ratio selon sa nature. */
export function formatRatio(key: string, x: number | null, currency: string | null): string {
  if (x === null) return 'n.s.'
  if (MULTIPLES.has(key)) return multiple(x)
  if (key === 'eps') return perShare(x, currency)
  if (key === 'revenue_growth') return signedPct(x)
  return pct(x)
}

/** Couleur d'une cellule de ratio : croissance et marges négatives, levier. */
export function ratioTone(key: string, x: number | null, leverage: Leverage | null): Tone {
  if (x === null) return 'neutral'
  if (key === 'net_debt_to_ebitda') return leverageTone(leverage)
  if (key === 'revenue_growth') return x >= 0 ? 'up' : 'down'
  return x < 0 ? 'down' : 'neutral'
}

export function leverageTone(level: Leverage | null): Tone {
  if (level === 'net_cash' || level === 'low') return 'up'
  if (level === 'high') return 'down'
  return 'neutral'
}

export const LEVERAGE_TEXT: Record<Leverage, string> = {
  net_cash: 'trésorerie nette',
  low: 'confortable',
  moderate: 'à surveiller',
  high: 'tendu',
}

export interface KpiItem {
  label: string
  value: string
  detail?: string
  tone: Tone
}

const last = <T>(xs: (T | null)[]): T | null => (xs.length ? (xs[xs.length - 1] ?? null) : null)

/** Chiffres clés du dernier exercice, selon le profil. */
export function keyFigures(data: Fundamentals): KpiItem[] {
  const amount = (key: string) => last(data.amounts.find((r) => r.key === key)?.values ?? [])
  const ratio = (key: string) => last(data.ratios.find((r) => r.key === key)?.values ?? [])
  const cur = data.currency
  const cagr = data.revenue_cagr
  const growth: KpiItem = {
    label: `${data.profile === 'financial' ? 'Revenus' : 'CA'} : croissance annuelle moyenne`,
    value: cagr ? signedPct(cagr.value) : 'n.s.',
    detail: cagr ? `${cagr.first} → ${cagr.last}` : undefined,
    tone: cagr ? (cagr.value >= 0 ? 'up' : 'down') : 'neutral',
  }
  const money = (label: string, x: number | null): KpiItem => ({
    label,
    value: compactAmount(x, cur),
    tone: x !== null && x < 0 ? 'down' : 'neutral',
  })
  const rate = (label: string, x: number | null): KpiItem => ({
    label,
    value: x === null ? 'n.s.' : pct(x),
    tone: x !== null && x < 0 ? 'down' : 'neutral',
  })
  const valuationKpi = (key: string, label: string): KpiItem => {
    const x = data.valuation_current?.[key] ?? null
    return {
      label,
      value: x === null ? 'n.s.' : multiple(x),
      detail: data.market ? 'au dernier cours' : 'pas de cours',
      tone: 'neutral',
    }
  }
  if (data.profile === 'financial') {
    return [
      money('Revenus', amount('revenue')),
      growth,
      money('Résultat net', amount('net_income')),
      rate('ROE', ratio('roe')),
      rate('Fonds propres / bilan', ratio('equity_to_assets')),
      valuationKpi('price_to_book', 'Cours / actif net'),
    ]
  }
  const lev = ratio('net_debt_to_ebitda')
  const level = last(data.leverage)
  return [
    money("Chiffre d'affaires", amount('revenue')),
    growth,
    rate("Marge d'EBITDA", ratio('ebitda_margin')),
    {
      label: 'Dette nette / EBITDA',
      value: lev === null ? (level === 'net_cash' ? 'Trésorerie nette' : 'n.s.') : multiple(lev),
      detail: level && lev !== null ? LEVERAGE_TEXT[level] : undefined,
      tone: leverageTone(level),
    },
    money('Free cash-flow', amount('free_cash_flow')),
    valuationKpi('per', 'PER'),
  ]
}

// --- Graphique d'évolution d'un indicateur ----------------------------------------------

export type ChartGroup = 'amounts' | 'ratios' | 'valuation'

export interface ChartOption {
  key: string
  label: string
  group: ChartGroup
}

const GROUPS: ChartGroup[] = ['amounts', 'ratios', 'valuation']

/** Lignes proposées dans le graphique : toutes celles qui ont au moins une valeur. */
export function chartOptions(data: Fundamentals): ChartOption[] {
  const current = data.valuation_current ?? {}
  return GROUPS.flatMap((group) =>
    (data[group] ?? [])
      .filter(
        (r) =>
          r.values.some((v) => v !== null) ||
          (group === 'valuation' && (current[r.key] ?? null) !== null),
      )
      .map((r) => ({ key: r.key, label: labelOf(r.key, data.profile), group })),
  )
}

/** Valeurs d'une ligne (poste, ratio ou valorisation) ; null si la clé est inconnue. */
export function rowValues(data: Fundamentals, key: string): (number | null)[] | null {
  for (const group of GROUPS) {
    const row = (data[group] ?? []).find((r) => r.key === key)
    if (row) return row.values
  }
  return null
}

/** Barres du graphique : une par exercice, plus « Actuel » pour la valorisation. */
export function chartSeries(
  data: Fundamentals,
  key: string,
): { labels: string[]; values: (number | null)[] } {
  const labels = data.years.map((y) => y.label)
  const values = rowValues(data, key) ?? []
  if ((data.valuation ?? []).some((r) => r.key === key)) {
    return { labels: [...labels, 'Actuel'], values: [...values, data.valuation_current?.[key] ?? null] }
  }
  return { labels, values }
}

/** Ligne exprimée en montant (devise des comptes) ? */
export function isAmount(data: Fundamentals, key: string): boolean {
  return data.amounts.some((r) => r.key === key) || VALUATION_AMOUNTS.has(key)
}

/** Mise en forme d'une valeur du graphique, poste, ratio ou valorisation. */
export function formatValue(data: Fundamentals, key: string, x: number | null): string {
  if (isAmount(data, key)) return compactAmount(x, data.currency)
  return formatRatio(key, x, data.currency)
}

export interface BarGeometry {
  x: number
  width: number
  /** Haut du rectangle et hauteur (toujours ≥ 0) ; null : pas de valeur. */
  y: number
  height: number
  negative: boolean
  value: number | null
}

/**
 * Barres verticales autour d'une ligne de zéro, dans un cadre `width` × `height` dont
 * `top` et `bottom` sont réservés aux étiquettes. Le zéro est toujours dans l'échelle.
 */
export function barLayout(
  values: (number | null)[],
  width: number,
  height: number,
  { top = 24, bottom = 24, gap = 0.4 }: { top?: number; bottom?: number; gap?: number } = {},
): { bars: BarGeometry[]; zeroY: number } {
  const known = values.filter((v): v is number => v !== null)
  let max = Math.max(0, ...known)
  let min = Math.min(0, ...known)
  if (max === min) max = 1
  // Place pour l'étiquette des barres négatives, sous la barre
  if (min < 0) min -= (max - min) * 0.08
  const plot = Math.max(1, height - top - bottom)
  const scale = (v: number) => top + ((max - v) / (max - min)) * plot
  const zeroY = scale(0)
  const slot = width / Math.max(1, values.length)
  const barWidth = Math.min(72, slot * (1 - gap))
  const bars = values.map((v, i) => {
    const x = i * slot + (slot - barWidth) / 2
    if (v === null) return { x, width: barWidth, y: zeroY, height: 0, negative: false, value: null }
    const y = scale(v)
    return {
      x,
      width: barWidth,
      y: Math.min(y, zeroY),
      height: Math.abs(zeroY - y),
      negative: v < 0,
      value: v,
    }
  })
  return { bars, zeroY }
}

/** Chemin SVG d'une barre arrondie (rayon 4) du côté opposé au zéro. */
export function barPath(b: BarGeometry, radius = 4): string {
  const r = Math.min(radius, b.height, b.width / 2)
  const { x, y, width: w, height: h } = b
  if (h <= 0) return ''
  if (b.negative) {
    // ancrée en haut (zéro), arrondie en bas
    return `M${x},${y}H${x + w}V${y + h - r}Q${x + w},${y + h} ${x + w - r},${y + h}H${x + r}Q${x},${y + h} ${x},${y + h - r}Z`
  }
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`
}

/** Variation sur un an d'un poste (pour l'infobulle) ; null si non calculable. */
export function yearOnYear(values: (number | null)[], i: number): number | null {
  const prev = i > 0 ? values[i - 1] : null
  const cur = values[i]
  if (prev === null || cur === null || prev <= 0) return null
  return cur / prev - 1
}
