<script lang="ts">
  // Positions ouvertes, triées par valeur (ordre de l'API). Cours dans sa devise de cotation ;
  // Perf. totale et Perf. jour suivent la bascule % / €. Dans une poche, les valeurs suivies
  // (non détenues) suivent, grisées : cours, variation du jour et tendance seulement.
  import type { PositionLine, WatchLine } from '../api'
  import { badge, fmt, formatDateTime, formatPrice, frDecimal, toneOf } from '../format'
  import type { Unit } from '../perf'
  import { analysisHref } from '../router.svelte'
  import Sparkline from './Sparkline.svelte'

  interface Props {
    positions: PositionLine[]
    unit: Unit
    spark: 'day' | 'month'
    sparklines: Record<string, number[]>
    /** « du portefeuille » ou « de la poche ». */
    weightOf?: string
    /** Valeurs suivies d'une poche. */
    watch?: WatchLine[]
  }

  let {
    positions,
    unit,
    spark,
    sparklines,
    weightOf = 'du portefeuille',
    watch = [],
  }: Props = $props()

  function perf(pct: number | null, eur: number): string {
    if (unit === 'eur') return fmt.signedEur(eur)
    return pct === null ? '—' : fmt.signedPct(pct)
  }

  function tone(x: number): string {
    return toneOf(x) === 'up' ? 'tone-up' : 'tone-down'
  }

  /** Historique incomplet (vente > détenu) et anomalies du journal (TTF sans achat…). */
  function warning(p: PositionLine): string {
    const lines = p.incomplete
      ? ['Historique incomplet : vente de plus de titres que détenus', ...p.anomalies]
      : ['À vérifier', ...p.anomalies]
    return lines.join('\n')
  }

  function staleTitle(p: PositionLine): string {
    return p.price_as_of
      ? `Cours en retard : dernier cours le ${formatDateTime(p.price_as_of)}`
      : 'Cours en retard'
  }
</script>

<div class="data-table-wrap">
  <table class="data-table">
    <thead>
      <tr>
        <th scope="col">Action</th>
        <th scope="col">Qté</th>
        <th scope="col">PRU</th>
        <th scope="col">Cours</th>
        <th scope="col">Valeur</th>
        <th scope="col">Perf. totale</th>
        <th scope="col">Perf. jour</th>
        <th scope="col">{spark === 'day' ? 'Tendance jour' : 'Tendance mois'}</th>
      </tr>
    </thead>
    <tbody>
      {#each positions as p (p.instrument_id)}
        <tr>
          <th scope="row">
            <div class="name">
              <span class="badge" aria-hidden="true">{badge(p.ticker, p.name)}</span>
              <span class="lines">
                <span class="strong">
                  <a class="open" href={analysisHref(p.instrument_id)} title="Ouvrir la fiche de {p.name}">{p.name}</a>
                  {#if p.incomplete || p.anomalies.length}
                    <span class="warn" role="img" aria-label={warning(p)} title={warning(p)}>
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                        <path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"></path>
                        <path d="M12 9v4"></path><path d="M12 17h.01"></path>
                      </svg>
                    </span>
                  {/if}
                </span>
                <span class="muted small">{fmt.pct1(p.weight)} {weightOf}</span>
              </span>
            </div>
          </th>
          <td>{frDecimal(p.quantity)}</td>
          <td>{p.pru_eur === null ? '—' : fmt.eur2(Number(p.pru_eur))}</td>
          <td>
            {#if p.has_price}
              {formatPrice(p.price, p.currency)}
              {#if p.stale}<span class="stale" role="img" aria-label={staleTitle(p)} title={staleTitle(p)}></span>{/if}
            {:else}
              <span class="chip" title="Aucun cours chargé : la position est comptée à son coût de revient">sans cours</span>
            {/if}
          </td>
          <td class="strong" class:muted={!p.has_price}>{fmt.eur0(p.value_eur)}</td>
          <td class="strong {p.has_price ? tone(p.unrealized_eur) : 'muted'}">
            {p.has_price ? perf(p.unrealized_pct, p.unrealized_eur) : '—'}
          </td>
          <td class={p.has_price ? tone(p.day_gain_eur) : 'muted'}>
            {p.has_price ? perf(p.day_return_pct, p.day_gain_eur) : '—'}
          </td>
          <td class="spark">
            {#if (sparklines[p.instrument_id] ?? []).length > 1}
              <Sparkline
                values={sparklines[p.instrument_id]}
                label="Tendance de {p.name} sur {spark === 'day' ? 'la journée' : 'un mois'}"
              />
            {:else}
              <span class="muted">—</span>
            {/if}
          </td>
        </tr>
      {/each}
      {#each watch as w (w.instrument_id)}
        <tr class="watch">
          <th scope="row">
            <div class="name">
              <span class="badge" aria-hidden="true">{badge(w.ticker, w.name)}</span>
              <span class="lines">
                <span class="strong"><a class="open" href={analysisHref(w.instrument_id)} title="Ouvrir la fiche de {w.name}">{w.name}</a></span>
                <span class="muted small">{w.sold ? 'Vendue' : 'Suivie'} · non détenue</span>
              </span>
            </div>
          </th>
          <td class="muted">—</td>
          <td class="muted">—</td>
          <td>
            {formatPrice(w.price, w.currency)}
            {#if w.stale}<span class="stale" role="img" aria-label="Cours en retard" title="Cours en retard"></span>{/if}
          </td>
          <td class="muted">—</td>
          <td class="muted">—</td>
          <td class={w.day_change_pct === null || unit === 'eur' ? 'muted' : tone(w.day_change_pct)}>
            {w.day_change_pct === null || unit === 'eur' ? '—' : fmt.signedPct(w.day_change_pct)}
          </td>
          <td class="spark">
            {#if (sparklines[w.instrument_id] ?? []).length > 1}
              <Sparkline
                values={sparklines[w.instrument_id]}
                label="Tendance de {w.name} sur {spark === 'day' ? 'la journée' : 'un mois'}"
              />
            {:else}
              <span class="muted">—</span>
            {/if}
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .name {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .badge {
    flex: 0 0 36px;
    height: 36px;
    border-radius: var(--radius-md);
    background: var(--color-chip-bg);
    color: var(--color-text-secondary);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 11px;
    font-weight: 700;
  }
  .lines {
    display: flex;
    flex-direction: column;
  }
  .strong {
    font-weight: 600;
  }
  .open {
    color: inherit;
    text-decoration: none;
  }
  .open:hover {
    color: var(--color-accent-text);
    text-decoration: underline;
  }
  .small {
    font-size: var(--text-xs);
    font-weight: 400;
  }
  .warn {
    display: inline-flex;
    vertical-align: -2px;
    margin-left: 4px;
    color: var(--color-down);
  }
  .stale {
    display: inline-block;
    width: 7px;
    height: 7px;
    margin-left: 6px;
    border-radius: 50%;
    background: var(--color-down);
    vertical-align: 1px;
  }
  .chip {
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--color-chip-bg);
    color: var(--color-text-muted);
    font-size: var(--text-xs);
    font-weight: 600;
  }
  .watch th .strong {
    color: var(--color-text-secondary);
  }
  .spark {
    width: 132px;
    padding-top: 8px;
    padding-bottom: 8px;
  }
</style>
