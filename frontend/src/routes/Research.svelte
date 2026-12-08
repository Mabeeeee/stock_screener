<script lang="ts">
  // Recherche avancée d'une valeur (#/recherche/42) : santé financière sur les derniers
  // exercices annuels (comptes, indicateurs dérivés), puis annonces (docs/annonces.md).
  // Voir docs/recherche.md.
  import { api, type Fundamentals } from '../lib/api'
  import { parseInstrumentId } from '../lib/analysis'
  import AnnouncementsCard from '../lib/components/AnnouncementsCard.svelte'
  import Button from '../lib/components/Button.svelte'
  import Card from '../lib/components/Card.svelte'
  import EmptyState from '../lib/components/EmptyState.svelte'
  import FundamentalsChart from '../lib/components/FundamentalsChart.svelte'
  import Kpi from '../lib/components/Kpi.svelte'
  import { badge, formatDateTime } from '../lib/format'
  import {
    chartOptions,
    compactAmount,
    formatRatio,
    formatValue,
    keyFigures,
    labelOf,
    META,
    ratioTone,
    rowValues,
  } from '../lib/research'
  import { analysisHref, href, router } from '../lib/router.svelte'

  const id = $derived(parseInstrumentId(router.param))
  let data = $state<Fundamentals | null>(null)
  let loading = $state(false)
  let refreshing = $state(false)
  let loadError = $state<string | null>(null)
  /** Indicateur du graphique d'évolution (gardé d'une valeur à l'autre s'il existe). */
  let chartKey = $state('revenue')
  let chartCard = $state<HTMLElement | null>(null)

  const options = $derived(data && data.status === 'ok' ? chartOptions(data) : [])
  const shownKey = $derived(
    options.some((o) => o.key === chartKey) ? chartKey : (options[0]?.key ?? null),
  )

  function showInChart(key: string) {
    chartKey = key
    chartCard?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }

  $effect(() => {
    const current = id
    data = null
    loadError = null
    if (current === null) return
    loading = true
    api
      .fundamentals(current)
      .then((d) => {
        if (id === current) data = d
      })
      .catch((e: Error) => {
        if (id === current) loadError = e.message
      })
      .finally(() => {
        if (id === current) loading = false
      })
  })

  async function refresh() {
    if (id === null) return
    const current = id
    refreshing = true
    try {
      const d = await api.refreshFundamentals(current)
      if (id === current) data = d
    } catch (e) {
      if (id === current) loadError = (e as Error).message
    } finally {
      refreshing = false
    }
  }

  const kpis = $derived(data && data.status === 'ok' ? keyFigures(data) : [])
  const hasEstimated = $derived(data?.amounts.some((r) => r.estimated.some(Boolean)) ?? false)
  const notApplicable = $derived(
    data ? data.not_applicable.map((k) => labelOf(k, data!.profile)).join(', ') : '',
  )
  const sourceLine = $derived.by(() => {
    if (!data) return ''
    const parts = [
      data.source === 'yfinance' ? 'Source : Yahoo Finance' : data.source && `Source : ${data.source}`,
      data.currency && `comptes en ${data.currency}`,
      data.industry,
      data.fetched_at && `lus le ${formatDateTime(data.fetched_at)}`,
    ]
    return parts.filter(Boolean).join(' · ')
  })
</script>

{#if id === null}
  <Card label="Recherche avancée">
    <EmptyState
      title="Recherche avancée"
      text="Ouvre une valeur dans l'Analyse, puis « Recherche avancée » sur sa fiche."
    >
      <a href={href('/analyse')}>Aller à l'Analyse</a>
    </EmptyState>
  </Card>
{:else if loadError && !data}
  <Card label="Recherche avancée">
    <EmptyState title="Santé financière indisponible" text={loadError}>
      <a href={analysisHref(id)}>Retour à la fiche</a>
    </EmptyState>
  </Card>
{:else if !data}
  <Card label="Recherche avancée">
    <EmptyState title="Chargement des comptes…" text={loading ? 'Lecture des derniers exercices annuels.' : undefined} />
  </Card>
{:else}
  <div class="page">
    <Card label="Santé financière de {data.name}">
      <div class="top">
        <div class="who">
          <span class="badge" aria-hidden="true">{badge(data.ticker, data.name)}</span>
          <div>
            <h1>{data.name}</h1>
            <p class="muted">
              Santé financière · <a href={analysisHref(data.instrument_id)}>Retour à la fiche</a>
            </p>
          </div>
        </div>
        {#if data.ticker}
          <Button onclick={refresh} disabled={refreshing}>
            {refreshing ? 'Actualisation…' : 'Actualiser'}
          </Button>
        {/if}
      </div>

      {#if data.error}
        <p class="warning" role="status">
          {data.status === 'ok' ? 'Comptes affichés depuis le cache : ' : ''}dernière lecture en échec ({data.error}).
        </p>
      {/if}

      {#if data.status === 'ok'}
        <div class="kpis">
          {#each kpis as k (k.label)}
            <Kpi label={k.label} value={k.value} detail={k.detail} tone={k.tone} />
          {/each}
        </div>
      {:else}
        <EmptyState
          title={data.status === 'no_ticker'
            ? 'Pas de ticker pour cette valeur'
            : data.status === 'empty'
              ? 'Aucun compte publié par la source'
              : 'Comptes pas encore lus'}
          text={data.status === 'no_ticker'
            ? "Sans cotation de référence, impossible d'interroger la source."
            : data.status === 'empty'
              ? 'Yahoo ne fournit pas de comptes pour cette valeur (ETF, valeur récente ou peu suivie).'
              : 'La source ne répond pas pour le moment. Réessaie avec « Actualiser ».'}
        />
      {/if}
    </Card>

    {#if data.status === 'ok'}
      {@const d = data}
      {#if shownKey}
        {@const key = shownKey}
        <div bind:this={chartCard}>
          <Card title="Évolution" meta={d.currency && d.amounts.some((r) => r.key === key) ? `en ${d.currency}` : undefined}>
            {#snippet actions()}
              <label class="visually-hidden" for="chart-key">Indicateur affiché</label>
              <select id="chart-key" class="input picker" value={key} onchange={(e) => (chartKey = e.currentTarget.value)}>
                <optgroup label="Comptes">
                  {#each options.filter((o) => o.group === 'amounts') as o (o.key)}<option value={o.key}>{o.label}</option>{/each}
                </optgroup>
                <optgroup label="Indicateurs">
                  {#each options.filter((o) => o.group === 'ratios') as o (o.key)}<option value={o.key}>{o.label}</option>{/each}
                </optgroup>
              </select>
            {/snippet}
            <p class="muted help">{META[key]?.help ?? ''}</p>
            <FundamentalsChart
              labels={d.years.map((y) => y.label)}
              values={rowValues(d, key) ?? []}
              format={(x) => formatValue(d, key, x)}
              label="{labelOf(key, d.profile)} par exercice"
              showChange={d.amounts.some((r) => r.key === key)}
            />
          </Card>
        </div>
      {/if}

      <Card title="Comptes annuels" meta={d.currency ? `en ${d.currency}` : undefined}>
        <div class="data-table-wrap">
          <table class="data-table fin">
            <thead>
              <tr>
                <th scope="col" class="metric">Poste</th>
                {#each d.years as y (y.period_end)}<th scope="col">{y.label}</th>{/each}
              </tr>
            </thead>
            <tbody>
              {#each d.amounts as row (row.key)}
                <tr class:sub={row.key === 'leases'}>
                  <th scope="row" class="metric" class:current={row.key === shownKey}>
                    <button type="button" class="row-link" title="{META[row.key]?.help ?? ''} — Afficher dans le graphique" onclick={() => showInChart(row.key)}>{labelOf(row.key, d.profile)}</button>
                  </th>
                  {#each row.values as v, i (i)}
                    <td class:tone-down={v !== null && v < 0 && row.key !== 'net_debt'}>
                      {compactAmount(v, d.currency)}{#if row.estimated[i]}<span class="star" title="Recalculé">*</span>{/if}
                    </td>
                  {/each}
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Indicateurs">
        <div class="data-table-wrap">
          <table class="data-table fin">
            <thead>
              <tr>
                <th scope="col" class="metric">Indicateur</th>
                {#each d.years as y (y.period_end)}<th scope="col">{y.label}</th>{/each}
              </tr>
            </thead>
            <tbody>
              {#each d.ratios as row (row.key)}
                <tr>
                  <th scope="row" class="metric" class:current={row.key === shownKey}>
                    <button type="button" class="row-link" title="{META[row.key]?.help ?? ''} — Afficher dans le graphique" onclick={() => showInChart(row.key)}>{labelOf(row.key, d.profile)}</button>
                  </th>
                  {#each row.values as v, i (i)}
                    <td class="tone-{ratioTone(row.key, v, d.leverage[i] ?? null)}">
                      {formatRatio(row.key, v, d.currency)}
                    </td>
                  {/each}
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
        <div class="notes muted">
          {#if d.revenue_cagr}
            <p>
              Croissance annuelle moyenne {d.profile === 'financial' ? 'des revenus' : 'du CA'} :
              {formatRatio('revenue_growth', d.revenue_cagr.value, d.currency)}
              sur {d.revenue_cagr.years} an{d.revenue_cagr.years > 1 ? 's' : ''}
              ({d.revenue_cagr.first} → {d.revenue_cagr.last}).
            </p>
          {/if}
          {#if d.profile === 'industrial'}
            <p>Dette nette / EBITDA : moins de 2× confortable · 2 à 3,5× à surveiller · plus de 3,5× tendu.</p>
          {/if}
          {#if notApplicable}
            <p>Non applicable pour une banque ou un assureur : {notApplicable}.</p>
          {/if}
          {#if hasEstimated}
            <p>* Recalculé faute d'être fourni par la source (dette nette : dette brute − loyers − trésorerie ; free cash-flow : flux d'exploitation − investissements).</p>
          {/if}
          <p>n.s. : non significatif (dénominateur nul ou négatif, ou donnée manquante). Survole un libellé pour sa définition, clique dessus pour l'afficher dans le graphique.</p>
          <p>{sourceLine}. Définitions standardisées par la source : les montants peuvent différer légèrement de ceux publiés par la société.</p>
        </div>
      </Card>
    {/if}

    <AnnouncementsCard instrumentId={data.instrument_id} />
  </div>
{/if}

<style>
  .page {
    display: flex;
    flex-direction: column;
    gap: 20px;
  }
  .top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
  }
  .who {
    display: flex;
    gap: 14px;
    align-items: center;
  }
  .badge {
    display: inline-grid;
    place-items: center;
    width: 44px;
    height: 44px;
    border-radius: var(--radius-md);
    background: var(--color-chip-bg);
    font-size: var(--text-xs);
    font-weight: 600;
  }
  h1 {
    font-size: 24px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  .warning {
    margin-top: 12px;
    color: var(--color-down);
    font-size: var(--text-sm);
  }
  .kpis {
    margin-top: 20px;
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 20px;
  }
  .fin {
    min-width: 640px;
  }
  .metric {
    text-align: left;
    font-weight: 500;
  }
  .row-link {
    border: 0;
    padding: 0;
    background: none;
    font: inherit;
    color: inherit;
    text-align: left;
    cursor: pointer;
  }
  .row-link:hover {
    color: var(--color-accent-text);
  }
  .current .row-link {
    color: var(--color-accent-text);
  }
  .picker {
    width: auto;
    min-width: 240px;
  }
  .help {
    font-size: var(--text-sm);
    margin-bottom: 36px;
  }
  .sub .metric {
    padding-left: 24px;
    font-weight: 400;
  }
  .sub .row-link {
    color: var(--color-text-muted);
  }
  .sub td {
    color: var(--color-text-muted);
  }
  .star {
    color: var(--color-text-muted);
    margin-left: 2px;
  }
  .notes {
    margin-top: 16px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: var(--text-sm);
  }
</style>
