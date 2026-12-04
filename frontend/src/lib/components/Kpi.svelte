<script lang="ts">
  import type { Tone } from '../format'

  interface Props {
    label: string
    value: string
    /** Complément entre parenthèses, ex. « (+12,40 %) ». */
    detail?: string
    tone?: Tone
    size?: 'lg' | 'md'
  }

  let { label, value, detail, tone = 'neutral', size = 'md' }: Props = $props()
</script>

<div class="kpi">
  <span class="label">{label}</span>
  <span class="value {size}" class:tone-up={tone === 'up'} class:tone-down={tone === 'down'}>
    {value}
    {#if detail}<span class="detail">({detail})</span>{/if}
  </span>
</div>

<style>
  .kpi {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .label {
    font-size: var(--text-sm);
    color: var(--color-text-muted);
  }
  .value.lg {
    font-size: 36px;
    font-weight: 700;
    letter-spacing: -0.02em;
  }
  .value.md {
    font-size: 22px;
    font-weight: 600;
  }
  .detail {
    font-size: 15px;
    font-weight: 500;
  }
</style>
