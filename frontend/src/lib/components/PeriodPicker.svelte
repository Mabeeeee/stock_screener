<script lang="ts">
  // Liste verticale des 8 périodes (Vue d'ensemble, Poches).
  import type { Period } from '../api'
  import { PERIODS } from '../perf'

  interface Props {
    value: Period
    onchange: (period: Period) => void
  }

  let { value, onchange }: Props = $props()
</script>

<div class="periods" role="group" aria-label="Période">
  {#each PERIODS as p (p.id)}
    <button type="button" aria-pressed={value === p.id} onclick={() => onchange(p.id)}>
      {p.label}
    </button>
  {/each}
</div>

<style>
  .periods {
    flex: 0 0 120px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  button {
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
  button:hover {
    background: var(--color-bg);
  }
  button[aria-pressed='true'] {
    background: var(--color-accent-soft);
    color: var(--color-accent-text);
    font-weight: 600;
  }
</style>
