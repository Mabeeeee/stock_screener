<script lang="ts">
  // Courbe de performance (Lightweight Charts) : performance cumulée en % ou gain cumulé en €,
  // autour d'une ligne du zéro en pointillés ; infobulle au survol. Axe du temps à l'heure de Paris.
  import {
    BaselineSeries,
    ColorType,
    CrosshairMode,
    LineStyle,
    createChart,
    type IChartApi,
    type ISeriesApi,
    type Time,
  } from 'lightweight-charts'
  import type { PerfPoint, Performance } from '../api'
  import { fmt, toneOf } from '../format'
  import { axisLabel, plotted, pointLabel, tickLabel, type Unit } from '../perf'

  interface Props {
    perf: Performance | null
    unit: Unit
    /** Texte lu par les lecteurs d'écran (résumé de la courbe). */
    label: string
  }

  let { perf, unit, label }: Props = $props()

  let container = $state<HTMLDivElement>()
  let chart: IChartApi | undefined
  let series: ISeriesApi<'Baseline'> | undefined
  let hover = $state<{ x: number; point: PerfPoint } | null>(null)

  const empty = $derived(!perf || perf.points.length < 2)

  function cssVar(name: string): string {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  }

  /** « #2457f5 » → « rgba(36, 87, 245, a) » */
  function alpha(hex: string, a: number): string {
    const n = Number.parseInt(hex.replace('#', ''), 16)
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`
  }

  $effect(() => {
    if (!container) return
    const accent = cssVar('--color-accent') || '#2457f5'
    chart = createChart(container, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: cssVar('--color-text-muted') || '#5b6472',
        fontFamily: cssVar('--font-sans') || 'Inter, system-ui, sans-serif',
        fontSize: 12,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: cssVar('--color-grid') || '#eef0f3' } },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.1, bottom: 0.08 } },
      timeScale: {
        borderVisible: false,
        fixLeftEdge: true,
        fixRightEdge: true,
        timeVisible: true, // graduations horaires pour Jour et Semaine (sinon : une date par tick)
        secondsVisible: false,
        tickMarkFormatter: (time: Time, type: number) => tickLabel(time, type),
      },
      localization: {
        locale: 'fr-FR',
        timeFormatter: (time: Time) => pointLabel(time),
      },
      crosshair: {
        mode: CrosshairMode.Magnet,
        vertLine: { labelVisible: false, color: cssVar('--color-zero-line') || '#9aa3b0' },
        horzLine: { visible: false, labelVisible: false },
      },
      handleScroll: false,
      handleScale: false,
    })
    series = chart.addSeries(BaselineSeries, {
      baseValue: { type: 'price', price: 0 },
      topLineColor: accent,
      bottomLineColor: accent,
      topFillColor1: alpha(accent, 0.12),
      topFillColor2: alpha(accent, 0.02),
      bottomFillColor1: alpha(accent, 0.02),
      bottomFillColor2: alpha(accent, 0.12),
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: true,
      crosshairMarkerRadius: 5,
      // Le zéro reste toujours visible
      autoscaleInfoProvider: (original: () => { priceRange: { minValue: number; maxValue: number } } | null) => {
        const r = original()
        if (!r) return r
        return {
          ...r,
          priceRange: {
            minValue: Math.min(0, r.priceRange.minValue),
            maxValue: Math.max(0, r.priceRange.maxValue),
          },
        }
      },
    })
    series.createPriceLine({
      price: 0,
      color: cssVar('--color-zero-line') || '#9aa3b0',
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: false,
    })
    chart.subscribeCrosshairMove((param) => {
      const points = perf?.points ?? []
      const index = param.logical === undefined ? -1 : Math.round(param.logical)
      if (!param.point || index < 0 || index >= points.length) {
        hover = null
        return
      }
      hover = { x: param.point.x, point: points[index] }
    })
    return () => {
      chart?.remove()
      chart = series = undefined
    }
  })

  // Données et unité
  $effect(() => {
    if (!chart || !series) return
    const u = unit
    chart.applyOptions({ localization: { priceFormatter: (v: number) => axisLabel(v, u) } })
    series.setData(
      (perf?.points ?? []).map((p) => ({ time: p.time as Time, value: plotted(p, u) })),
    )
    chart.timeScale().fitContent()
    hover = null
  })

  const tipLeft = $derived(
    hover ? Math.min(Math.max(hover.x - 100, 0), (container?.clientWidth ?? 400) - 260) : 0,
  )
</script>

<div class="chart" role="img" aria-label={label}>
  <div class="canvas" bind:this={container} class:hidden={empty}></div>
  {#if empty}
    <p class="empty muted">Pas encore assez de données sur cette période.</p>
  {/if}
  {#if hover}
    <div class="tip" style:left="{tipLeft}px" aria-hidden="true">
      <span class="muted">{pointLabel(hover.point.time)}</span>
      <span class="strong {toneOf(hover.point.return_pct) === 'up' ? 'tone-up' : 'tone-down'}">
        {fmt.signedPct(hover.point.return_pct)} · {fmt.signedEur(hover.point.gain_eur)}
      </span>
      <span class="muted">Valeur {fmt.eur0(hover.point.value_eur)}</span>
    </div>
  {/if}
</div>

<style>
  .chart {
    position: relative;
    height: 320px;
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
  .tip {
    position: absolute;
    top: 0;
    z-index: 2;
    min-width: 200px;
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 8px 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
    box-shadow: 0 4px 12px rgba(14, 20, 32, 0.08);
    font-size: var(--text-sm);
    pointer-events: none;
  }
  .strong {
    font-weight: 600;
  }
</style>
