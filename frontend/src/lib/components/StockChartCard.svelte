<script lang="ts">
  // Carte « Graphique » de la fiche : période, moyennes mobiles, outils de tracé, et le
  // graphique en chandeliers. Les tracés sont gardés en base, par valeur (voir docs/analyse.md).
  import { untrack } from 'svelte'
  import { api, type Drawing, type DrawingIn, type MaLength, type Period, type StockChart } from '../api'
  import type { ChartTool } from '../analysis'
  import { MA_COLORS, MA_LENGTHS, analysisPrefs } from '../analysis-prefs.svelte'
  import { PERIODS } from '../perf'
  import { serverStatus } from '../status.svelte'
  import CandleChart from './CandleChart.svelte'
  import PeriodPicker from './PeriodPicker.svelte'

  interface Props {
    instrumentId: number
    name: string
  }

  let { instrumentId, name }: Props = $props()

  let chart = $state<StockChart | null>(null)
  let drawings = $state<Drawing[]>([])
  let tool = $state<ChartTool>('none')
  let confirmClear = $state(false)
  let error = $state<string | null>(null)

  const TOOLS: { id: Exclude<ChartTool, 'none'>; label: string; hint: string }[] = [
    { id: 'trend', label: 'Tendance', hint: 'Clique deux points du graphique. Échap pour annuler.' },
    { id: 'hline', label: 'Horizontale', hint: 'Clique au prix voulu.' },
    { id: 'erase', label: 'Gomme', hint: 'Clique sur un tracé pour le supprimer.' },
  ]

  const hint = $derived(TOOLS.find((t) => t.id === tool)?.hint ?? null)
  const periodLabel = $derived(PERIODS.find((p) => p.id === analysisPrefs.period)?.long ?? '')
  const maUnit = $derived(chart?.ma_unit === 'week' ? 'semaines' : 'séances')
  const intervalLabel = $derived(
    { '5m': 'bougies de 5 min', '30m': 'bougies de 30 min', '1d': 'bougies quotidiennes', '1wk': 'bougies hebdomadaires' }[
      chart?.interval ?? '1d'
    ],
  )

  async function loadChart(id: number, period: Period) {
    try {
      const result = await api.chart(id, period)
      if (id === instrumentId && period === analysisPrefs.period) chart = result
      error = null
    } catch (e) {
      error = (e as Error).message
    }
  }

  async function loadDrawings(id: number) {
    try {
      const result = await api.drawings(id)
      if (id === instrumentId) drawings = result
    } catch (e) {
      error = (e as Error).message
    }
  }

  // Nouvelle valeur : graphique et tracés
  $effect(() => {
    const id = instrumentId
    untrack(() => {
      chart = null
      drawings = []
      tool = 'none'
      confirmClear = false
      loadChart(id, analysisPrefs.period)
      loadDrawings(id)
    })
  })

  // Nouveaux cours : le graphique se met à jour (les premiers cours d'une valeur aussi)
  let lastQuotes: string | null | undefined = undefined
  $effect(() => {
    const asOf = serverStatus.status?.quotes_as_of ?? null
    if (asOf === lastQuotes) return
    const first = lastQuotes === undefined
    lastQuotes = asOf
    if (!first) untrack(() => loadChart(instrumentId, analysisPrefs.period))
  })

  /** Appelé par la fiche quand les premiers cours d'une valeur arrivent. */
  export function reload() {
    loadChart(instrumentId, analysisPrefs.period)
  }

  function pickPeriod(period: Period) {
    analysisPrefs.period = period
    analysisPrefs.save()
    loadChart(instrumentId, period)
  }

  function toggleAverage(length: MaLength) {
    analysisPrefs.averages = { ...analysisPrefs.averages, [length]: !analysisPrefs.averages[length] }
    analysisPrefs.save()
  }

  function pickTool(id: ChartTool) {
    tool = tool === id ? 'none' : id
    confirmClear = false
  }

  async function add(drawing: DrawingIn) {
    try {
      const created = await api.addDrawing(instrumentId, drawing)
      drawings = [...drawings, created]
      if (drawing.kind === 'HLINE' || drawing.kind === 'TREND') tool = 'none'
    } catch (e) {
      error = (e as Error).message
    }
  }

  async function remove(id: number) {
    try {
      await api.deleteDrawing(id)
      drawings = drawings.filter((d) => d.id !== id)
      if (!drawings.length) tool = 'none'
    } catch (e) {
      error = (e as Error).message
    }
  }

  async function clearAll() {
    try {
      await api.clearDrawings(instrumentId)
      drawings = []
      tool = 'none'
    } catch (e) {
      error = (e as Error).message
    } finally {
      confirmClear = false
    }
  }
</script>

<section class="card" aria-label="Graphique de {name}">
  <PeriodPicker value={analysisPrefs.period} onchange={pickPeriod} />
  <div class="main">
    <div class="toolbar">
      <div class="group" role="group" aria-label="Moyennes mobiles">
        <span class="muted small">MM ({maUnit})</span>
        {#each MA_LENGTHS as length (length)}
          <button
            type="button"
            class="toggle"
            aria-pressed={analysisPrefs.averages[length]}
            disabled={!chart?.ma_unit}
            title={chart?.ma_unit ? `Moyenne mobile sur ${length} ${maUnit}` : 'Moyennes mobiles à partir de 3 mois'}
            onclick={() => toggleAverage(length)}
          >
            <span class="swatch" style:background={MA_COLORS[length]}></span>{length}
          </button>
        {/each}
      </div>
      <div class="group" role="group" aria-label="Outils de tracé">
        {#each TOOLS as t (t.id)}
          <button
            type="button"
            class="toggle"
            aria-pressed={tool === t.id}
            disabled={t.id === 'erase' && !drawings.length}
            onclick={() => pickTool(t.id)}
          >
            {t.label}
          </button>
        {/each}
        {#if confirmClear}
          <span class="confirm">
            Effacer {drawings.length} tracé{drawings.length > 1 ? 's' : ''} ?
            <button type="button" class="link danger" onclick={clearAll}>Oui</button>
            <button type="button" class="link" onclick={() => (confirmClear = false)}>Non</button>
          </span>
        {:else}
          <button
            type="button"
            class="link"
            disabled={!drawings.length}
            onclick={() => {
              confirmClear = true
              tool = 'none'
            }}
          >
            Tout effacer
          </button>
        {/if}
      </div>
    </div>

    <!-- Place réservée : choisir un outil ne décale pas le graphique -->
    <p class="hint muted small" aria-live="polite">{hint ?? ''}</p>
    {#if error}<p class="notice error">{error}</p>{/if}

    {#if chart}
      <CandleChart
        {chart}
        {drawings}
        averages={analysisPrefs.averages}
        {tool}
        label="Cours de {name} sur {periodLabel}, {intervalLabel}"
        onadd={add}
        ondelete={remove}
      />
    {:else}
      <p class="muted loading">Chargement du graphique…</p>
    {/if}
  </div>
</section>

<style>
  .card {
    display: flex;
    gap: 24px;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-card);
    padding: 24px 28px;
  }
  .main {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px 24px;
  }
  .group {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .toggle {
    height: 32px;
    padding: 0 10px;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    border: 1px solid var(--color-border-control);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
    color: var(--color-text-secondary);
    font-size: var(--text-sm);
    font-weight: 500;
    cursor: pointer;
  }
  .toggle[aria-pressed='true'] {
    border-color: var(--color-accent);
    background: var(--color-accent-soft);
    color: var(--color-accent-text);
  }
  .toggle:disabled {
    cursor: default;
    opacity: 0.5;
  }
  .swatch {
    width: 12px;
    height: 3px;
    border-radius: 2px;
  }
  .link {
    border: 0;
    background: none;
    padding: 0 4px;
    color: var(--color-accent-text);
    font-size: var(--text-sm);
    font-weight: 500;
    cursor: pointer;
  }
  .link:disabled {
    color: var(--color-text-muted);
    cursor: default;
  }
  .link.danger {
    color: var(--color-down);
  }
  .confirm {
    font-size: var(--text-sm);
  }
  .small {
    font-size: var(--text-xs);
  }
  .hint {
    min-height: 18px;
  }
  .loading {
    height: 460px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
</style>
