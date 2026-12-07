<script lang="ts">
  // Graphique en chandeliers (Lightweight Charts) : chandeliers, volume en bas, moyennes
  // mobiles, et tracés de l'utilisateur. Les lignes horizontales sont des lignes de prix de la
  // série (étiquette sur l'axe) ; les lignes de tendance sont dessinées dans un calque SVG
  // au-dessus du graphique, à partir de leurs instants et de leurs prix (voir docs/analyse.md).
  import {
    CandlestickSeries,
    ColorType,
    CrosshairMode,
    HistogramSeries,
    LineSeries,
    LineStyle,
    createChart,
    type IChartApi,
    type IPriceLine,
    type ISeriesApi,
    type Logical,
    type Time,
  } from 'lightweight-charts'
  import type { Drawing, DrawingIn, MaLength, StockChart } from '../api'
  import {
    type ChartTool as Tool,
    barChange,
    distanceToSegment,
    formatVolume,
    logicalToTime,
    timeToLogical,
    toSeconds,
  } from '../analysis'
  import { MA_COLORS, MA_LENGTHS } from '../analysis-prefs.svelte'
  import { fmt, formatPrice, toneOf } from '../format'
  import { pointLabel, tickLabel } from '../perf'

  interface Props {
    chart: StockChart | null
    drawings: Drawing[]
    averages: Record<MaLength, boolean>
    tool: Tool
    /** Texte lu par les lecteurs d'écran. */
    label: string
    onadd: (drawing: DrawingIn) => void
    ondelete: (id: number) => void
  }

  let { chart: data, drawings, averages, tool, label, onadd, ondelete }: Props = $props()

  const HIT_PX = 8

  let container = $state<HTMLDivElement>()
  let api: IChartApi | undefined
  let candles: ISeriesApi<'Candlestick'> | undefined
  let volume: ISeriesApi<'Histogram'> | undefined
  const lines = new Map<MaLength, ISeriesApi<'Line'>>()
  const priceLines = new Map<number, IPriceLine>()

  /** Incrémenté quand l'échelle change (données, taille) : recalcule le calque SVG. */
  let layout = $state(0)
  let hoverIndex = $state<number | null>(null)
  let pending = $state<{ t: number; p: number } | null>(null)
  let cursor = $state<{ x: number; y: number } | null>(null)
  let eraseId = $state<number | null>(null)

  const bars = $derived(data?.bars ?? [])
  const times = $derived(bars.map((b) => toSeconds(b.time)))
  const empty = $derived(bars.length < 2)
  const cur = $derived(data?.currency ?? null)

  function cssVar(name: string, fallback: string): string {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback
  }

  function alpha(hex: string, a: number): string {
    const n = Number.parseInt(hex.replace('#', ''), 16)
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`
  }

  const up = cssVar('--color-up', '#0b7a4b')
  const down = cssVar('--color-down', '#b54708')
  const drawColor = cssVar('--color-text', '#0e1420')

  /** Lightweight Charts redessine à l'image suivante : on attend deux images avant de relire
   * les coordonnées (sinon le calque utilise l'ancienne échelle). */
  function relayout() {
    requestAnimationFrame(() => requestAnimationFrame(() => (layout += 1)))
  }

  // --- Création du graphique ------------------------------------------------------------

  $effect(() => {
    if (!container) return
    api = createChart(container, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: cssVar('--color-text-muted', '#5b6472'),
        fontFamily: cssVar('--font-sans', 'Inter, system-ui, sans-serif'),
        fontSize: 12,
        attributionLogo: true,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: cssVar('--color-grid', '#eef0f3') } },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.16, bottom: 0.26 } },
      timeScale: {
        borderVisible: false,
        fixLeftEdge: true,
        fixRightEdge: true,
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: (time: Time, type: number) => tickLabel(time, type),
      },
      localization: {
        locale: 'fr-FR',
        timeFormatter: (time: Time) => pointLabel(time),
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { labelVisible: false, color: cssVar('--color-zero-line', '#9aa3b0') },
        horzLine: { color: cssVar('--color-zero-line', '#9aa3b0') },
      },
      // Période choisie à gauche, pas de défilement ni de zoom (comme la Vue d'ensemble)
      handleScroll: false,
      handleScale: false,
    })
    candles = api.addSeries(CandlestickSeries, {
      upColor: up,
      downColor: down,
      wickUpColor: up,
      wickDownColor: down,
      borderVisible: false,
      priceLineVisible: false,
    })
    volume = api.addSeries(HistogramSeries, {
      priceScaleId: 'volume',
      priceFormat: { type: 'volume' },
      priceLineVisible: false,
      lastValueVisible: false,
    })
    api.priceScale('volume').applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } })
    for (const length of MA_LENGTHS) {
      lines.set(
        length,
        api.addSeries(LineSeries, {
          color: MA_COLORS[length],
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        }),
      )
    }
    api.subscribeCrosshairMove((param) => {
      if (tool !== 'none') return // le calque gère le survol
      const i = param.logical === undefined ? null : Math.round(param.logical)
      hoverIndex = param.point && i !== null && i >= 0 && i < bars.length ? i : null
    })
    api.timeScale().subscribeSizeChange(relayout)
    api.timeScale().subscribeVisibleLogicalRangeChange(relayout)
    return () => {
      priceLines.clear()
      lines.clear()
      api?.remove()
      api = candles = volume = undefined
    }
  })

  // --- Données --------------------------------------------------------------------------

  $effect(() => {
    if (!api || !candles || !volume) return
    const intraday = data?.interval === '5m' || data?.interval === '30m'
    api.applyOptions({ timeScale: { timeVisible: intraday } })
    api.applyOptions({ localization: { priceFormatter: (v: number) => formatPrice(v, null) } })
    candles.setData(
      bars.map((b) => ({ time: b.time as Time, open: b.open, high: b.high, low: b.low, close: b.close })),
    )
    volume.setData(
      bars.map((b) => ({
        time: b.time as Time,
        value: b.volume ?? 0,
        color: alpha(b.close >= b.open ? up : down, 0.35),
      })),
    )
    for (const length of MA_LENGTHS) {
      const points = data?.averages.find((a) => a.length === length)?.points ?? []
      lines.get(length)?.setData(points.map((p) => ({ time: p.time as Time, value: p.value })))
    }
    api.timeScale().fitContent()
    hoverIndex = null
    relayout()
  })

  $effect(() => {
    for (const length of MA_LENGTHS) lines.get(length)?.applyOptions({ visible: averages[length] })
  })

  // Lignes horizontales : lignes de prix de la série
  $effect(() => {
    if (!candles) return
    const wanted = new Map(drawings.filter((d) => d.kind === 'HLINE').map((d) => [d.id, d]))
    for (const [id, line] of priceLines) {
      if (!wanted.has(id)) {
        candles.removePriceLine(line)
        priceLines.delete(id)
      }
    }
    for (const [id, d] of wanted) {
      const color = id === eraseId ? down : drawColor
      const existing = priceLines.get(id)
      if (existing) existing.applyOptions({ color })
      else {
        priceLines.set(
          id,
          candles.createPriceLine({
            price: d.p1,
            color,
            lineWidth: 1,
            lineStyle: LineStyle.Solid,
            axisLabelVisible: true,
          }),
        )
      }
    }
  })

  // --- Calque des tracés ----------------------------------------------------------------

  function x(t: number): number | null {
    const logical = timeToLogical(t, times)
    if (logical === null || !api) return null
    // logicalToCoordinate n'accepte que des index entiers (un index fractionnaire donne 0) :
    // on interpole entre les deux barres voisines (un vendredi dans une barre hebdomadaire…)
    const scale = api.timeScale()
    const i = Math.floor(logical)
    const a = scale.logicalToCoordinate(i as Logical)
    const b = scale.logicalToCoordinate((i + 1) as Logical)
    return a === null || b === null ? null : a + (logical - i) * (b - a)
  }

  function y(p: number): number | null {
    return candles?.priceToCoordinate(p) ?? null
  }

  const pane = $derived.by(() => {
    void layout
    if (!api) return { width: 0, height: 0 }
    return { width: api.timeScale().width(), height: api.paneSize(0).height }
  })

  const segments = $derived.by(() => {
    void layout
    void bars
    return drawings
      .filter((d) => d.kind === 'TREND' && d.t1 !== null && d.t2 !== null && d.p2 !== null)
      .map((d) => {
        const [x1, y1, x2, y2] = [x(d.t1!), y(d.p1), x(d.t2!), y(d.p2!)]
        return x1 === null || y1 === null || x2 === null || y2 === null
          ? null
          : { id: d.id, x1, y1, x2, y2 }
      })
      .filter((s) => s !== null)
  })

  const preview = $derived.by(() => {
    void layout
    if (!pending || !cursor) return null
    const [x1, y1] = [x(pending.t), y(pending.p)]
    return x1 === null || y1 === null ? null : { x1, y1, x2: cursor.x, y2: cursor.y }
  })

  /** Point du calque → instant et prix. */
  function at(px: number, py: number): { t: number; p: number } | null {
    const logical = api?.timeScale().coordinateToLogical(px)
    const price = candles?.coordinateToPrice(py)
    if (logical === null || logical === undefined || price === null || price === undefined) return null
    const t = logicalToTime(logical, times)
    return t === null || !(price > 0) ? null : { t, p: price }
  }

  function nearest(px: number, py: number): number | null {
    let best: { id: number; d: number } | null = null
    for (const s of segments) {
      const d = distanceToSegment({ x: px, y: py }, { x: s.x1, y: s.y1 }, { x: s.x2, y: s.y2 })
      if (d <= HIT_PX && (!best || d < best.d)) best = { id: s.id, d }
    }
    for (const h of drawings.filter((d) => d.kind === 'HLINE')) {
      const ly = y(h.p1)
      const d = ly === null ? Infinity : Math.abs(py - ly)
      if (d <= HIT_PX && (!best || d < best.d)) best = { id: h.id, d }
    }
    return best?.id ?? null
  }

  function onMove(event: MouseEvent) {
    cursor = { x: event.offsetX, y: event.offsetY }
    const logical = api?.timeScale().coordinateToLogical(event.offsetX)
    const i = logical === null || logical === undefined ? null : Math.round(logical)
    hoverIndex = i !== null && i >= 0 && i < bars.length ? i : null
    eraseId = tool === 'erase' ? nearest(event.offsetX, event.offsetY) : null
  }

  function onLeave() {
    cursor = null
    hoverIndex = null
    eraseId = null
  }

  function onClick(event: MouseEvent) {
    const px = event.offsetX
    const py = event.offsetY
    if (tool === 'erase') {
      const id = nearest(px, py)
      if (id !== null) ondelete(id)
      eraseId = null
      return
    }
    const point = at(px, py)
    if (!point) return
    if (tool === 'hline') {
      onadd({ kind: 'HLINE', p1: point.p, t1: null, t2: null, p2: null })
    } else if (tool === 'trend') {
      if (!pending) pending = point
      else if (point.t !== pending.t) {
        onadd({ kind: 'TREND', t1: pending.t, p1: pending.p, t2: point.t, p2: point.p })
        pending = null
      }
    }
  }

  // Changer d'outil annule une ligne de tendance commencée ; Échap aussi
  $effect(() => {
    void tool
    pending = null
    eraseId = null
  })

  function onKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape' && pending) pending = null
  }

  // --- Légende --------------------------------------------------------------------------

  const shownIndex = $derived(hoverIndex ?? (bars.length ? bars.length - 1 : null))
  const shown = $derived(shownIndex === null ? null : bars[shownIndex])
  const change = $derived(shownIndex === null ? null : barChange(bars, shownIndex))
  const maValues = $derived.by(() => {
    if (!shown || !data) return []
    return data.averages
      .filter((a) => averages[a.length])
      .map((a) => ({
        length: a.length,
        value: a.points.find((p) => p.time === shown.time)?.value ?? null,
      }))
  })
</script>

<svelte:window onkeydown={onKeydown} />

<div class="chart" role="img" aria-label={label}>
  <div class="canvas" bind:this={container} class:hidden={empty}></div>
  {#if empty}
    <p class="empty muted">Pas encore assez de cours sur cette période.</p>
  {:else}
    <svg
      class="overlay"
      class:active={tool !== 'none'}
      class:erase={tool === 'erase'}
      width={pane.width}
      height={pane.height}
      onmousemove={tool !== 'none' ? onMove : undefined}
      onmouseleave={onLeave}
      onclick={tool !== 'none' ? onClick : undefined}
      aria-hidden="true"
    >
      {#each segments as s (s.id)}
        <line
          x1={s.x1}
          y1={s.y1}
          x2={s.x2}
          y2={s.y2}
          stroke={s.id === eraseId ? down : drawColor}
          stroke-width={s.id === eraseId ? 3 : 1.5}
          stroke-linecap="round"
        />
        <circle cx={s.x1} cy={s.y1} r="3" fill={s.id === eraseId ? down : drawColor} />
        <circle cx={s.x2} cy={s.y2} r="3" fill={s.id === eraseId ? down : drawColor} />
      {/each}
      {#if preview}
        <line
          x1={preview.x1}
          y1={preview.y1}
          x2={preview.x2}
          y2={preview.y2}
          stroke={drawColor}
          stroke-width="1.5"
          stroke-dasharray="4 4"
        />
        <circle cx={preview.x1} cy={preview.y1} r="3" fill={drawColor} />
      {/if}
      {#if tool === 'hline' && cursor}
        <line x1="0" x2={pane.width} y1={cursor.y} y2={cursor.y} stroke={drawColor} stroke-width="1" stroke-dasharray="4 4" />
      {/if}
    </svg>

    {#if shown}
      <div class="legend" aria-hidden="true">
        <span class="muted">{pointLabel(shown.time as Time)}</span>
        <span>
          <span class="muted">O</span> {formatPrice(shown.open, cur)}
          <span class="muted">H</span> {formatPrice(shown.high, cur)}
          <span class="muted">B</span> {formatPrice(shown.low, cur)}
          <span class="muted">C</span> {formatPrice(shown.close, cur)}
          {#if change !== null}<span class="strong tone-{toneOf(change)}">{fmt.signedPct(change)}</span>{/if}
          <span class="muted">Vol.</span> {formatVolume(shown.volume)}
        </span>
        {#if maValues.length}
          <span class="mas">
            {#each maValues as m (m.length)}
              <span class="ma"><span class="swatch" style:background={MA_COLORS[m.length]}></span>MM{m.length} {m.value === null ? '—' : formatPrice(m.value, cur)}</span>
            {/each}
          </span>
        {/if}
      </div>
    {/if}
  {/if}
</div>

<style>
  .chart {
    position: relative;
    height: 460px;
  }
  .canvas {
    position: absolute;
    inset: 0;
  }
  .canvas.hidden {
    visibility: hidden;
  }
  .empty {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .overlay {
    position: absolute;
    top: 0;
    left: 0;
    z-index: 2;
    pointer-events: none;
  }
  .overlay.active {
    pointer-events: auto;
    cursor: crosshair;
  }
  .overlay.erase {
    cursor: pointer;
  }
  .legend {
    position: absolute;
    top: 0;
    left: 0;
    z-index: 3;
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 4px 8px;
    border-radius: var(--radius-sm);
    background: rgba(255, 255, 255, 0.85);
    font-size: var(--text-xs);
    pointer-events: none;
  }
  .strong {
    font-weight: 600;
  }
  .mas {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 12px;
  }
  .ma {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .swatch {
    width: 12px;
    height: 2px;
    border-radius: 1px;
  }
</style>
