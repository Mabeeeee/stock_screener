<script lang="ts">
  // Synthèse : valeur, plus-value latente, plus-value réalisée, variation de la période,
  // bascule % / €, et ce qui fausse les chiffres (valeurs sans cours, cours en retard…).
  import type { Performance, Period, PortfolioSummary } from '../api'
  import { fmt, toneOf } from '../format'
  import { periodChange, periodLong, type Unit } from '../perf'
  import Kpi from './Kpi.svelte'
  import SegmentedControl from './SegmentedControl.svelte'

  interface Props {
    summary: PortfolioSummary
    perf: Performance | null
    period: Period
    unit: Unit
  }

  let { summary, perf, period, unit = $bindable() }: Props = $props()

  const realized = $derived(Number(summary.realized_eur))
  const plural = (n: number, one: string, many: string) => `${n} ${n > 1 ? many : one}`
  const warnings = $derived(
    [
      summary.missing_prices &&
        plural(summary.missing_prices, 'valeur sans cours', 'valeurs sans cours') +
          ' (comptée' + (summary.missing_prices > 1 ? 's' : '') + ' à leur coût)',
      summary.stale_prices && plural(summary.stale_prices, 'cours en retard', 'cours en retard'),
      summary.incomplete &&
        plural(summary.incomplete, 'historique incomplet', 'historiques incomplets'),
    ].filter(Boolean) as string[],
  )
</script>

<section class="card" aria-label="Synthèse">
  <div class="kpis">
    <Kpi label="Valeur du portefeuille" value={fmt.eur2(summary.value_eur)} size="lg" />
    <Kpi
      label="Plus-value latente"
      value={fmt.signedEur(summary.unrealized_eur)}
      detail={summary.unrealized_pct === null ? undefined : fmt.signedPct(summary.unrealized_pct)}
      tone={toneOf(summary.unrealized_eur)}
    />
    <Kpi label="Plus-value réalisée" value={fmt.signedEur(realized)} tone={realized ? toneOf(realized) : 'neutral'} />
    <Kpi
      label="Variation · {periodLong(period, perf)}"
      value={perf ? periodChange(perf, unit) : '…'}
      tone={perf ? toneOf(perf.gain_eur) : 'neutral'}
    />
    <div class="unit">
      <SegmentedControl
        label="Unité"
        bind:value={unit}
        options={[
          { value: 'pct', label: 'en %' },
          { value: 'eur', label: 'en euros' },
        ]}
      />
    </div>
  </div>
  {#if warnings.length}
    <p class="warnings muted">{warnings.join(' · ')}</p>
  {/if}
</section>

<style>
  .card {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-card);
    padding: 24px 28px;
  }
  .kpis {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 24px 56px;
  }
  .unit {
    margin-left: auto;
  }
  .warnings {
    margin-top: 12px;
    font-size: var(--text-sm);
  }
</style>
