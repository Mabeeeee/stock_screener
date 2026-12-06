<script lang="ts">
  // Vue d'ensemble : synthèse, courbe de performance, positions, journal des transactions.
  // Se recharge quand de nouveaux cours arrivent (`quotes_as_of`) et après chaque saisie.
  import { untrack } from 'svelte'
  import { api, type Performance, type Period, type Portfolio, type Trade, type Written } from '../lib/api'
  import Button from '../lib/components/Button.svelte'
  import Card from '../lib/components/Card.svelte'
  import EmptyState from '../lib/components/EmptyState.svelte'
  import ManualEntryModal from '../lib/components/ManualEntryModal.svelte'
  import PerfChart from '../lib/components/PerfChart.svelte'
  import PositionsTable from '../lib/components/PositionsTable.svelte'
  import SegmentedControl from '../lib/components/SegmentedControl.svelte'
  import SummaryCard from '../lib/components/SummaryCard.svelte'
  import TransactionJournal from '../lib/components/TransactionJournal.svelte'
  import { PERIODS, periodChange, periodLong } from '../lib/perf'
  import { prefs } from '../lib/prefs.svelte'
  import { href } from '../lib/router.svelte'
  import { serverStatus } from '../lib/status.svelte'

  const JOURNAL_PREVIEW = 10

  let portfolio = $state<Portfolio | null>(null)
  let trades = $state<Trade[] | null>(null)
  let sparklines = $state<Record<string, number[]>>({})
  /** Courbes déjà chargées depuis le dernier rechargement, par période. */
  let curves = $state<Partial<Record<Period, Performance>>>({})
  let error = $state<string | null>(null)
  let manualOpen = $state(false)
  let warnings = $state<string[]>([])
  let journalOpen = $state(false)
  let journalAll = $state(false)

  const perf = $derived(curves[prefs.period] ?? null)
  const empty = $derived(trades !== null && trades.length === 0)

  async function loadCurve(period: Period) {
    if (curves[period]) return
    try {
      const curve = await api.performance(period)
      curves = { ...curves, [period]: curve }
    } catch (e) {
      error = (e as Error).message
    }
  }

  async function loadSparklines() {
    try {
      sparklines = await api.sparklines(prefs.spark)
    } catch (e) {
      error = (e as Error).message
    }
  }

  /** Tout recharger : nouveaux cours, ou journal modifié. */
  async function reload() {
    error = null
    curves = {}
    try {
      const [p, t] = await Promise.all([api.portfolio(), api.transactions()])
      portfolio = p
      trades = t
    } catch (e) {
      error = (e as Error).message
      return
    }
    await Promise.all([loadCurve(prefs.period), loadSparklines()])
  }

  // Au montage, puis à chaque nouvelle heure de cours
  let lastQuotes: string | null | undefined = undefined
  $effect(() => {
    const asOf = serverStatus.status?.quotes_as_of ?? null
    if (asOf === lastQuotes) return
    lastQuotes = asOf
    untrack(reload)
  })

  function pickPeriod(period: Period) {
    prefs.period = period
    prefs.save()
    loadCurve(period)
  }

  function pickSpark(range: 'day' | 'month') {
    prefs.spark = range
    prefs.save()
    loadSparklines()
  }

  function saved(written: Written) {
    warnings = written.warnings
    reload()
  }

  const chartLabel = $derived(
    perf
      ? `Performance du portefeuille sur ${periodLong(prefs.period, perf)} : ${periodChange(perf, prefs.unit)}`
      : 'Performance du portefeuille',
  )
  const shownTrades = $derived(
    trades ? (journalAll ? trades : trades.slice(0, JOURNAL_PREVIEW)) : [],
  )
</script>

{#if error}<p class="notice error" role="alert">{error}</p>{/if}
{#if warnings.length}
  <div class="notice" role="status">
    {#each warnings as w (w)}<p>{w}</p>{/each}
  </div>
{/if}

{#snippet importButtons()}
  <a class="button-link" href={href('/import')}>Importer des avis</a>
  <Button variant="primary" onclick={() => (manualOpen = true)}>Importer manuellement une valeur</Button>
{/snippet}

{#if empty}
  <Card label="Bienvenue">
    <EmptyState
      title="Ton portefeuille est vide"
      text="Importe tes avis d'opéré Fortuneo (avec leurs avis de TTF), ou saisis à la main une position que tu détiens déjà."
    >
      <div class="buttons">{@render importButtons()}</div>
    </EmptyState>
  </Card>
{:else if portfolio}
  <SummaryCard summary={portfolio.summary} {perf} period={prefs.period} bind:unit={prefs.unit} />

  <section class="card perf" aria-label="Courbe de performance">
    <div class="periods" role="group" aria-label="Période">
      {#each PERIODS as p (p.id)}
        <button type="button" aria-pressed={prefs.period === p.id} onclick={() => pickPeriod(p.id)}>
          {p.label}
        </button>
      {/each}
    </div>
    <div class="plot">
      <PerfChart {perf} unit={prefs.unit} label={chartLabel} />
    </div>
  </section>

  <Card title="Positions" meta={`${portfolio.positions.length} valeur${portfolio.positions.length > 1 ? 's' : ''}`}>
    {#snippet actions()}
      {@render importButtons()}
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
    {#if portfolio.positions.length}
      <PositionsTable
        positions={portfolio.positions}
        unit={prefs.unit}
        spark={prefs.spark}
        {sparklines}
      />
    {:else}
      <EmptyState title="Aucune position ouverte" text="Toutes les valeurs du journal ont été vendues." />
    {/if}
  </Card>

  <Card title="Transactions" meta={trades ? `${trades.length}` : undefined}>
    {#snippet actions()}
      <Button onclick={() => (journalOpen = !journalOpen)} aria-expanded={journalOpen}>
        {journalOpen ? 'Masquer le journal' : 'Afficher le journal'}
      </Button>
    {/snippet}
    {#if journalOpen && trades}
      <TransactionJournal trades={shownTrades} ondeleted={reload} />
      {#if trades.length > JOURNAL_PREVIEW}
        <div class="more">
          <Button onclick={() => (journalAll = !journalAll)}>
            {journalAll ? `Afficher les ${JOURNAL_PREVIEW} dernières` : `Tout afficher (${trades.length})`}
          </Button>
        </div>
      {/if}
    {/if}
  </Card>
{/if}

<ManualEntryModal bind:open={manualOpen} onsaved={saved} />

<style>
  .card {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-card);
    padding: 24px 28px;
  }
  .perf {
    display: flex;
    flex-wrap: wrap;
    gap: 24px;
  }
  .periods {
    flex: 0 0 120px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .periods button {
    height: var(--control-height);
    padding: 0 14px;
    border: 0;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-secondary);
    font-weight: 500;
    text-align: left;
    cursor: pointer;
  }
  .periods button:hover {
    background: var(--color-bg);
  }
  .periods button[aria-pressed='true'] {
    background: var(--color-accent-soft);
    color: var(--color-accent-text);
    font-weight: 600;
  }
  .plot {
    flex: 999 1 560px;
    min-width: 0;
  }
  .button-link {
    height: var(--touch-height);
    padding: 0 16px;
    border: 1px solid var(--color-border-control);
    border-radius: var(--radius-sm);
    display: inline-flex;
    align-items: center;
    color: var(--color-text);
    font-weight: 500;
    text-decoration: none;
  }
  .button-link:hover {
    background: var(--color-bg);
    color: var(--color-text);
  }
  .buttons {
    display: flex;
    gap: 10px;
    margin-top: 12px;
  }
  .trend {
    margin-left: 12px;
    font-size: var(--text-sm);
  }
  .more {
    display: flex;
    justify-content: center;
    margin-top: 12px;
  }
</style>
