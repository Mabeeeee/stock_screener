<script lang="ts">
  // Fiche d'une valeur : en-tête (cours, variation du jour), indicateurs de marché (séance,
  // 52 semaines, volume moyen 3 mois) et ma position. Voir docs/analyse.md.
  import type { Sheet } from '../api'
  import {
    formatVolume,
    fromHigh,
    quoteMoment,
    rangePosition,
    signedPrice,
  } from '../analysis'
  import { badge, fmt, formatDate, formatPrice, frDecimal, toneOf } from '../format'
  import { prefs } from '../prefs.svelte'
  import { href } from '../router.svelte'
  import Card from './Card.svelte'

  interface Props {
    sheet: Sheet
    /** Cours en cours de chargement (valeur tout juste ouverte). */
    loading: boolean
    priceError: string | null
  }

  let { sheet, loading, priceError }: Props = $props()

  const quote = $derived(sheet.quote)
  const position = $derived(sheet.position)
  const realized = $derived(Number(sheet.realized_eur))
  const cur = $derived(sheet.currency)
  const range = $derived(
    quote && sheet.low_52w && sheet.high_52w
      ? rangePosition(quote.price, sheet.low_52w.price, sheet.high_52w.price)
      : null,
  )
  const offHigh = $derived(quote && sheet.high_52w ? fromHigh(quote.price, sheet.high_52w.price) : null)
  const identity = $derived(
    [sheet.ticker ?? 'sans ticker', sheet.market ?? sheet.mic, sheet.currency, sheet.isin]
      .filter(Boolean)
      .join(' · '),
  )

  function openPocket(id: number) {
    prefs.pocketId = id
    prefs.save()
  }
</script>

<Card label="Fiche de {sheet.name}">
  <div class="top">
    <div class="who">
      <span class="badge" aria-hidden="true">{badge(sheet.ticker, sheet.name)}</span>
      <div>
        <h1>{sheet.name}</h1>
        <p class="muted">
          {identity}
          · <a href={href(`/recherche/${sheet.instrument_id}`)}>Recherche avancée</a>
        </p>
        {#if position || sheet.pockets.length || sheet.kind === 'ETF'}
          <ul class="chips" aria-label="Étiquettes">
            {#if sheet.kind === 'ETF'}<li class="chip">ETF</li>{/if}
            {#if position}<li class="chip held">En portefeuille</li>{/if}
            {#each sheet.pockets as p (p.id)}
              <li>
                <a class="chip pocket" href={href('/poches')} onclick={() => openPocket(p.id)} title="Ouvrir la poche {p.name}">{p.name}</a>
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    </div>

    <div class="price" aria-live="polite">
      {#if quote}
        <span class="last">{formatPrice(quote.price, cur)}</span>
        {#if quote.change !== null && quote.change_pct !== null}
          <span class="change tone-{toneOf(quote.change)}">
            {signedPrice(quote.change, cur)} ({fmt.signedPct(quote.change_pct)})
            <span class="muted when">aujourd'hui</span>
          </span>
        {/if}
        <span class="muted small">
          Cours au {quoteMoment(quote.as_of)}
          {#if quote.stale}<span class="late">· en retard</span>{/if}
        </span>
      {:else if loading}
        <span class="muted">Chargement des cours…</span>
      {:else if !sheet.ticker}
        <span class="muted">Pas de ticker : aucun cours à charger.</span>
      {:else}
        <span class="muted">Aucun cours disponible.</span>
        {#if priceError}<span class="muted small">{priceError}</span>{/if}
      {/if}
    </div>
  </div>

  {#if quote || sheet.high_52w}
    <dl class="stats">
      <div>
        <dt>Séance</dt>
        <dd>
          {#if sheet.session}
            {formatPrice(sheet.session.low, cur)} – {formatPrice(sheet.session.high, cur)}
          {:else}—{/if}
        </dd>
      </div>
      <div>
        <dt>Ouverture</dt>
        <dd>{sheet.session ? formatPrice(sheet.session.open, cur) : '—'}</dd>
      </div>
      <div>
        <dt>Clôture veille</dt>
        <dd>{formatPrice(quote?.previous_close ?? null, cur)}</dd>
      </div>
      <div>
        <dt>Volume du jour</dt>
        <dd>{formatVolume(sheet.session?.volume ?? null)}</dd>
      </div>
      <div>
        <dt>Plus haut 52 sem.</dt>
        <dd>
          {sheet.high_52w ? formatPrice(sheet.high_52w.price, cur) : '—'}
          {#if sheet.high_52w}<span class="muted small sub">le {formatDate(sheet.high_52w.day)}</span>{/if}
        </dd>
      </div>
      <div>
        <dt>Plus bas 52 sem.</dt>
        <dd>
          {sheet.low_52w ? formatPrice(sheet.low_52w.price, cur) : '—'}
          {#if sheet.low_52w}<span class="muted small sub">le {formatDate(sheet.low_52w.day)}</span>{/if}
        </dd>
      </div>
      <div>
        <dt>Volume moyen 3 mois</dt>
        <dd>
          {formatVolume(sheet.avg_volume_3m)}
          {#if sheet.volume_sessions}<span class="muted small sub">sur {sheet.volume_sessions} séances</span>{/if}
        </dd>
      </div>
      <div>
        <dt>Écart au plus haut</dt>
        <dd class={offHigh !== null && offHigh < 0 ? 'tone-down' : ''}>
          {offHigh === null ? '—' : fmt.signedPct(offHigh)}
        </dd>
      </div>
    </dl>

    {#if range !== null && sheet.low_52w && sheet.high_52w}
      <div class="range">
        <span class="small muted">{formatPrice(sheet.low_52w.price, cur)}</span>
        <div
          class="track"
          role="img"
          aria-label="Cours à {Math.round(range * 100)} % de l'intervalle 52 semaines, du plus bas au plus haut"
        >
          <span class="marker" style:left="{range * 100}%"></span>
        </div>
        <span class="small muted">{formatPrice(sheet.high_52w.price, cur)}</span>
      </div>
    {/if}
  {/if}
</Card>

{#if position || realized}
  <Card title="Ma position" meta={position ? 'tous comptes' : 'soldée'}>
    <dl class="stats">
      {#if position}
        <div>
          <dt>Quantité</dt>
          <dd>{frDecimal(position.quantity)}</dd>
        </div>
        <div>
          <dt>PRU</dt>
          <dd>{position.pru_eur === null ? '—' : fmt.eur2(Number(position.pru_eur))}</dd>
        </div>
        <div>
          <dt>Valeur</dt>
          <dd class:muted={!position.has_price}>{fmt.eur2(position.value_eur)}</dd>
        </div>
        <div>
          <dt>Plus-value latente</dt>
          <dd class={position.has_price ? `tone-${toneOf(position.unrealized_eur)}` : 'muted'}>
            {#if position.has_price}
              {fmt.signedEur(position.unrealized_eur)}
              {#if position.unrealized_pct !== null}<span class="small">({fmt.signedPct(position.unrealized_pct)})</span>{/if}
            {:else}—{/if}
          </dd>
        </div>
        <div>
          <dt>Variation du jour</dt>
          <dd class={position.has_price ? `tone-${toneOf(position.day_gain_eur)}` : 'muted'}>
            {#if position.has_price}
              {fmt.signedEur(position.day_gain_eur)}
              {#if position.day_return_pct !== null}<span class="small">({fmt.signedPct(position.day_return_pct)})</span>{/if}
            {:else}—{/if}
          </dd>
        </div>
        <div>
          <dt>Poids</dt>
          <dd>{fmt.pct1(position.weight)} <span class="muted small">du portefeuille</span></dd>
        </div>
      {/if}
      <div>
        <dt>Plus-value réalisée</dt>
        <dd class={realized ? `tone-${toneOf(realized)}` : ''}>{fmt.signedEur(realized)}</dd>
      </div>
    </dl>
    {#if position?.incomplete}
      <p class="notice">Historique incomplet : plus de titres vendus que détenus. PRU et plus-values sont à vérifier.</p>
    {/if}
  </Card>
{/if}

<style>
  .top {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 16px 32px;
  }
  .who {
    display: flex;
    gap: 14px;
    min-width: 0;
  }
  .badge {
    flex: 0 0 48px;
    height: 48px;
    border-radius: var(--radius-lg);
    background: var(--color-chip-bg);
    color: var(--color-text-secondary);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 13px;
    font-weight: 700;
  }
  h1 {
    font-size: 24px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  .chips {
    list-style: none;
    margin: 8px 0 0;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .chip {
    display: inline-block;
    padding: 2px 10px;
    border-radius: 999px;
    background: var(--color-chip-bg);
    color: var(--color-text-secondary);
    font-size: var(--text-xs);
    font-weight: 600;
    text-decoration: none;
  }
  .chip.held {
    background: var(--color-accent-soft);
    color: var(--color-accent-text);
  }
  a.chip:hover {
    color: var(--color-accent-hover);
    text-decoration: underline;
  }

  .price {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 2px;
    text-align: right;
  }
  .last {
    font-size: 36px;
    font-weight: 700;
    letter-spacing: -0.02em;
    line-height: 1.1;
  }
  .change {
    font-size: 16px;
    font-weight: 600;
  }
  .when {
    font-weight: 400;
    font-size: var(--text-sm);
  }
  .late {
    color: var(--color-down);
  }

  .stats {
    margin: 24px 0 0;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: 16px 24px;
  }
  .stats div {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  dt {
    font-size: var(--text-sm);
    color: var(--color-text-muted);
  }
  dd {
    margin: 0;
    font-size: 16px;
    font-weight: 600;
  }
  .small {
    font-size: var(--text-xs);
    font-weight: 400;
  }
  .sub {
    display: block;
  }

  .range {
    margin-top: 20px;
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .track {
    position: relative;
    flex: 1;
    height: 6px;
    border-radius: 999px;
    background: var(--color-segment-bg);
  }
  .marker {
    position: absolute;
    top: 50%;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--color-accent);
    border: 2px solid var(--color-surface);
    box-shadow: var(--shadow-segment);
    transform: translate(-50%, -50%);
  }
  .notice {
    margin-top: 16px;
  }
</style>
