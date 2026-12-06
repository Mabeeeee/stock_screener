<script lang="ts">
  // Poches : cartes (variation sur la période), synthèse et courbe de la poche choisie,
  // valeurs détenues et suivies. Période, unité et tendance partagées avec la Vue d'ensemble.
  import { untrack } from 'svelte'
  import {
    api,
    type Performance,
    type Period,
    type PocketCard,
    type PocketDetail,
    type PositionLine,
  } from '../lib/api'
  import Button from '../lib/components/Button.svelte'
  import Card from '../lib/components/Card.svelte'
  import Kpi from '../lib/components/Kpi.svelte'
  import PerfChart from '../lib/components/PerfChart.svelte'
  import PeriodPicker from '../lib/components/PeriodPicker.svelte'
  import PocketModal from '../lib/components/PocketModal.svelte'
  import PositionsTable from '../lib/components/PositionsTable.svelte'
  import SegmentedControl from '../lib/components/SegmentedControl.svelte'
  import Sparkline from '../lib/components/Sparkline.svelte'
  import { fmt, toneOf } from '../lib/format'
  import { periodChange, periodLong } from '../lib/perf'
  import { cardChange, cardMeta, selectedPocket } from '../lib/pockets'
  import { prefs } from '../lib/prefs.svelte'
  import { serverStatus } from '../lib/status.svelte'

  let cards = $state<PocketCard[] | null>(null)
  let detail = $state<PocketDetail | null>(null)
  let curves = $state<Partial<Record<Period, Performance>>>({})
  let sparklines = $state<Record<string, number[]>>({})
  let positions = $state<PositionLine[]>([])
  let error = $state<string | null>(null)
  let modalOpen = $state(false)
  let editing = $state(false)

  const perf = $derived(curves[prefs.period] ?? null)
  const selectedId = $derived(detail?.id ?? null)
  const summary = $derived(detail?.summary ?? null)
  const holds = $derived((detail?.positions.length ?? 0) > 0)

  async function loadCards() {
    try {
      cards = await api.pockets(prefs.period)
    } catch (e) {
      error = (e as Error).message
    }
  }

  async function loadCurve(period: Period) {
    if (!detail || curves[period]) return
    const id = detail.id
    try {
      const curve = await api.performance(period, detail.instrument_ids)
      if (detail?.id === id) curves = { ...curves, [period]: curve }
    } catch (e) {
      error = (e as Error).message
    }
  }

  async function loadSparklines() {
    if (!detail) return
    try {
      sparklines = await api.sparklines(prefs.spark, detail.instrument_ids)
    } catch (e) {
      error = (e as Error).message
    }
  }

  async function show(id: number | null) {
    prefs.pocketId = id
    prefs.save()
    curves = {}
    sparklines = {}
    if (id === null) {
      detail = null
      return
    }
    try {
      detail = await api.pocket(id)
    } catch (e) {
      error = (e as Error).message
      return
    }
    await Promise.all([loadCurve(prefs.period), loadSparklines()])
  }

  /** Tout recharger : nouveaux cours, ou poche modifiée. */
  async function reload(focus: number | null = prefs.pocketId) {
    error = null
    await loadCards()
    if (cards) await show(selectedPocket(cards, focus))
  }

  let lastQuotes: string | null | undefined = undefined
  $effect(() => {
    const asOf = serverStatus.status?.quotes_as_of ?? null
    if (asOf === lastQuotes) return
    lastQuotes = asOf
    untrack(() => reload())
  })

  function pickPeriod(period: Period) {
    prefs.period = period
    prefs.save()
    loadCards()
    loadCurve(period)
  }

  function pickSpark(range: 'day' | 'month') {
    prefs.spark = range
    prefs.save()
    loadSparklines()
  }

  async function openModal(edit: boolean) {
    editing = edit
    try {
      positions = (await api.portfolio()).positions
    } catch {
      positions = []
    }
    modalOpen = true
  }

  const chartLabel = $derived(
    detail && perf
      ? `Performance de la poche ${detail.name} sur ${periodLong(prefs.period, perf)} : ${periodChange(perf, prefs.unit)}`
      : 'Performance de la poche',
  )
  const realized = $derived(Number(summary?.realized_eur ?? 0))
  const valuesCount = $derived(detail ? detail.positions.length + detail.watch.length : 0)
</script>

{#if error}<p class="notice error" role="alert">{error}</p>{/if}

<section class="pockets" aria-label="Mes poches">
  <div class="title">
    <h1>Mes poches</h1>
    <span class="muted">Variation sur {periodLong(prefs.period, perf)}</span>
  </div>
  <div class="grid">
    {#each cards ?? [] as c (c.id)}
      <button type="button" class="pocket" aria-pressed={c.id === selectedId} onclick={() => show(c.id)}>
        <span class="names">
          <span class="name">{c.name}</span>
          <span class="muted small">{cardMeta(c)}</span>
        </span>
        <span class="bottom">
          <span
            class="change"
            class:tone-up={c.return_pct !== null && toneOf(c.gain_eur) === 'up'}
            class:tone-down={c.return_pct !== null && toneOf(c.gain_eur) === 'down'}
            class:muted={c.return_pct === null}>{cardChange(c, prefs.unit)}</span
          >
          {#if c.spark.length > 1}
            <Sparkline values={c.spark} label="Tendance de la poche {c.name}" width={80} height={28} />
          {/if}
        </span>
      </button>
    {/each}
    <button type="button" class="new" onclick={() => openModal(false)}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"></path></svg>
      Nouvelle poche
    </button>
  </div>
  {#if cards && cards.length === 0}
    <p class="muted">
      Une poche regroupe des valeurs autour d'une thématique (énergie, semi-conducteurs…), détenues
      ou simplement suivies. Crée ta première poche.
    </p>
  {/if}
</section>

{#if detail && summary}
  <section class="card" aria-label="Synthèse de la poche">
    <div class="head">
      <div class="heading">
        <span class="eyebrow">Thématique</span>
        <h2>{detail.name}</h2>
      </div>
      <Button onclick={() => openModal(true)}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4z"></path><path d="M13.5 6.5l4 4"></path></svg>
        Modifier la poche
      </Button>
      <div class="unit">
        <SegmentedControl
          label="Unité"
          bind:value={prefs.unit}
          onchange={() => prefs.save()}
          options={[
            { value: 'pct', label: 'en %' },
            { value: 'eur', label: 'en euros' },
          ]}
        />
      </div>
    </div>

    <div class="kpis">
      <Kpi label="Valeur de la poche" value={holds ? fmt.eur2(summary.value_eur) : '—'} size="lg" />
      <Kpi
        label="Plus-value latente"
        value={holds ? fmt.signedEur(summary.unrealized_eur) : '—'}
        detail={holds && summary.unrealized_pct !== null ? fmt.signedPct(summary.unrealized_pct) : undefined}
        tone={holds ? toneOf(summary.unrealized_eur) : 'neutral'}
      />
      <Kpi label="Plus-value réalisée" value={fmt.signedEur(realized)} tone={realized ? toneOf(realized) : 'neutral'} />
      <Kpi
        label="Variation · {periodLong(prefs.period, perf)}"
        value={perf && perf.points.some((p) => p.value_eur) ? periodChange(perf, prefs.unit) : '—'}
        tone={perf && perf.points.some((p) => p.value_eur) ? toneOf(perf.gain_eur) : 'neutral'}
      />
      <Kpi
        label="Poids dans le portefeuille"
        value={detail.portfolio_weight === null ? '—' : fmt.pct1(detail.portfolio_weight)}
      />
    </div>

    <div class="chart">
      <PeriodPicker value={prefs.period} onchange={pickPeriod} />
      <div class="plot">
        <PerfChart perf={perf && perf.points.some((p) => p.value_eur) ? perf : null} unit={prefs.unit} label={chartLabel} />
      </div>
    </div>
  </section>

  <Card title="Valeurs de la poche" meta={`${valuesCount} valeur${valuesCount > 1 ? 's' : ''}`}>
    {#snippet actions()}
      <span class="muted trend">Tendance</span>
      <SegmentedControl
        label="Mini-graphique"
        value={prefs.spark}
        onchange={pickSpark}
        options={[
          { value: 'day', label: 'Jour' },
          { value: 'month', label: 'Mois' },
        ]}
      />
    {/snippet}
    <PositionsTable
      positions={detail.positions}
      watch={detail.watch}
      unit={prefs.unit}
      spark={prefs.spark}
      {sparklines}
      weightOf="de la poche"
    />
  </Card>
{/if}

<PocketModal
  bind:open={modalOpen}
  pocket={editing ? detail : null}
  {positions}
  onsaved={(id) => reload(id)}
  ondeleted={() => reload(null)}
/>

<style>
  .pockets {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .title {
    display: flex;
    align-items: baseline;
    gap: 12px;
  }
  h1 {
    font-size: 20px;
    font-weight: 600;
  }
  .title .muted {
    font-size: var(--text-sm);
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
    gap: 12px;
  }
  .pocket {
    min-height: 104px;
    padding: 14px 16px;
    margin: 1px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    background: var(--color-surface);
    color: var(--color-text);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 10px;
    text-align: left;
    cursor: pointer;
  }
  .pocket:hover {
    border-color: var(--color-border-control);
  }
  .pocket[aria-pressed='true'] {
    margin: 0;
    border: 2px solid var(--color-accent);
    box-shadow: 0 0 0 3px var(--color-accent-soft);
  }
  .bottom {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 8px;
  }
  .bottom :global(svg) {
    margin-left: 0;
    flex: none;
  }
  .names {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .name {
    font-weight: 600;
    font-size: 15px;
  }
  .small {
    font-size: var(--text-xs);
  }
  .change {
    font-size: 20px;
    font-weight: 700;
  }
  .new {
    min-height: 104px;
    border: 1.5px dashed var(--color-border-control);
    border-radius: var(--radius-lg);
    background: transparent;
    color: var(--color-text-secondary);
    font-weight: 600;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    cursor: pointer;
  }
  .new:hover {
    border-color: var(--color-accent);
    color: var(--color-accent-text);
  }
  .card {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-card);
    padding: 24px 28px;
    display: flex;
    flex-direction: column;
    gap: 20px;
  }
  .head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px 16px;
  }
  .heading {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .eyebrow {
    font-size: var(--text-xs);
    color: var(--color-text-muted);
    text-transform: uppercase;
    letter-spacing: 0.06em;
    font-weight: 600;
  }
  h2 {
    font-size: 26px;
    font-weight: 700;
    letter-spacing: -0.02em;
  }
  .unit {
    margin-left: auto;
  }
  .kpis {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 20px 56px;
  }
  .chart {
    display: flex;
    flex-wrap: wrap;
    gap: 24px;
    border-top: 1px solid var(--color-grid);
    padding-top: 20px;
  }
  .plot {
    flex: 999 1 560px;
    min-width: 0;
  }
  .trend {
    font-size: var(--text-sm);
  }
</style>
