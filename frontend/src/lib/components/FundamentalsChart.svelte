<script lang="ts">
  // Évolution d'un indicateur sur les exercices : une barre par exercice, valeur écrite
  // dessus, infobulle au survol (variation sur un an). Voir docs/recherche.md.
  import { barLayout, barPath, yearOnYear } from '../research'
  import { fmt } from '../format'

  interface Props {
    labels: string[]
    values: (number | null)[]
    format: (x: number | null) => string
    /** Libellé lu par les lecteurs d'écran (« Chiffre d'affaires par exercice »). */
    label: string
    /** Variation sur un an dans l'infobulle (postes en montant ; pas pour les ratios). */
    showChange?: boolean
    height?: number
  }

  let { labels, values, format, label, showChange = false, height = 240 }: Props = $props()

  let width = $state(0)
  let hovered = $state<number | null>(null)

  const TOP = 26
  const BOTTOM = 28
  const layout = $derived(barLayout(values, width, height, { top: TOP, bottom: BOTTOM }))
  const slot = $derived(width / Math.max(1, values.length))

  const tooltip = $derived.by(() => {
    if (hovered === null) return null
    const v = values[hovered]
    const change = showChange ? yearOnYear(values, hovered) : null
    return {
      left: hovered * slot + slot / 2,
      title: labels[hovered],
      value: v === null ? 'non fourni' : format(v),
      change: change === null ? null : `${fmt.signedPct(change)} sur un an`,
    }
  })
</script>

<div class="chart" bind:clientWidth={width}>
  {#if width > 0}
    <svg {width} {height} viewBox="0 0 {width} {height}" role="img" aria-label={label}>
      <line class="zero" x1="0" x2={width} y1={layout.zeroY} y2={layout.zeroY}></line>
      {#each layout.bars as b, i (i)}
        <g class:dim={hovered !== null && hovered !== i}>
          {#if b.value !== null && b.height > 0}
            <path d={barPath(b)} class:negative={b.negative} class="bar"></path>
          {/if}
          <text
            class="value"
            x={b.x + b.width / 2}
            y={b.value === null ? layout.zeroY - 8 : b.negative ? b.y + b.height + 15 : b.y - 8}
            text-anchor="middle">{b.value === null ? 'n.d.' : format(b.value)}</text
          >
          <text class="year" x={b.x + b.width / 2} y={height - 8} text-anchor="middle">{labels[i]}</text>
        </g>
        <!-- zone de survol : toute la colonne, plus large que la barre -->
        <rect
          class="hit"
          x={i * slot}
          y="0"
          width={slot}
          {height}
          role="presentation"
          onmouseenter={() => (hovered = i)}
          onmouseleave={() => (hovered = null)}
        ></rect>
      {/each}
    </svg>
    {#if tooltip}
      <div class="tooltip" style:left="{tooltip.left}px">
        <strong>{tooltip.title}</strong>
        <span>{tooltip.value}</span>
        {#if tooltip.change}<span class="muted">{tooltip.change}</span>{/if}
      </div>
    {/if}
  {/if}
</div>

<style>
  .chart {
    position: relative;
    width: 100%;
  }
  svg {
    display: block;
    overflow: visible;
  }
  .zero {
    stroke: var(--color-zero-line);
    stroke-width: 1;
  }
  .bar {
    fill: var(--color-accent);
  }
  .bar.negative {
    fill: var(--color-down);
  }
  g {
    transition: opacity 120ms;
  }
  g.dim {
    opacity: 0.45;
  }
  .value {
    font-size: var(--text-sm);
    font-weight: 600;
    fill: var(--color-text);
  }
  .year {
    font-size: var(--text-xs);
    fill: var(--color-text-muted);
  }
  .hit {
    fill: transparent;
  }
  .tooltip {
    position: absolute;
    top: 0;
    transform: translate(-50%, -100%);
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 8px 10px;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    box-shadow: var(--shadow-segment);
    font-size: var(--text-sm);
    white-space: nowrap;
    pointer-events: none;
  }
</style>
