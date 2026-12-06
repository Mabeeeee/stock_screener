<script lang="ts">
  import { api, type Trade, type Written } from '../lib/api'
  import Button from '../lib/components/Button.svelte'
  import Card from '../lib/components/Card.svelte'
  import EmptyState from '../lib/components/EmptyState.svelte'
  import ManualEntryModal from '../lib/components/ManualEntryModal.svelte'
  import TransactionJournal from '../lib/components/TransactionJournal.svelte'
  import { href } from '../lib/router.svelte'

  let trades = $state<Trade[] | null>(null)
  let error = $state<string | null>(null)
  let manualOpen = $state(false)
  let warnings = $state<string[]>([])

  async function load() {
    try {
      trades = await api.transactions()
    } catch (e) {
      error = (e as Error).message
    }
  }

  function saved(written: Written) {
    warnings = written.warnings
    load()
  }

  load()
</script>

<Card label="Vue d'ensemble">
  <EmptyState
    title="Vue d'ensemble"
    text="Valeur du portefeuille, courbe de performance et positions arrivent en phase 2."
  />
</Card>

<Card title="Transactions" meta={trades ? `${trades.length}` : undefined}>
  {#snippet actions()}
    <a class="button-link" href={href('/import')}>Importer des avis PDF</a>
    <Button variant="primary" onclick={() => (manualOpen = true)}>Importer manuellement une valeur</Button>
  {/snippet}

  {#if warnings.length}
    <div class="notice" role="status">
      {#each warnings as w (w)}<p>{w}</p>{/each}
    </div>
  {/if}
  {#if error}
    <p class="notice error" role="alert">{error}</p>
  {:else if trades && trades.length === 0}
    <EmptyState
      title="Aucune transaction"
      text="Importe tes avis d'opéré Fortuneo, ou saisis à la main une position que tu détiens déjà."
    />
  {:else if trades}
    <TransactionJournal {trades} ondeleted={load} />
  {/if}
</Card>

<ManualEntryModal bind:open={manualOpen} onsaved={saved} />

<style>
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
  .notice {
    margin-bottom: 12px;
  }
</style>
