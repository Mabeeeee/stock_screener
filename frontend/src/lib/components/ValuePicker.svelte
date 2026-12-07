<script lang="ts">
  // Choix d'une valeur : référentiel local à la frappe, puis Yahoo à la demande (une valeur
  // absente du référentiel y est ajoutée quand on la choisit).
  import { untrack } from 'svelte'
  import type { OnlineHit, SearchHit } from '../api'
  import { InstrumentSearch } from '../search.svelte'

  interface Props {
    value: SearchHit | null
    label?: string
    /** Texte de départ (nom ou ISIN lu sur un avis). */
    initialQuery?: string
    onpick?: (hit: SearchHit) => void
  }

  let { value = $bindable(), label = 'Valeur', initialQuery = '', onpick }: Props = $props()

  // Texte de départ seulement : la saisie prend ensuite le relais
  const search = new InstrumentSearch(untrack(() => initialQuery))
  const id = `vp-${Math.random().toString(36).slice(2, 8)}`

  async function pickOnline(hit: OnlineHit) {
    const added = await search.addOnline(hit)
    if (added) pick(added)
  }

  function pick(hit: SearchHit) {
    value = hit
    search.clear()
    onpick?.(hit)
  }

  $effect(() => {
    if (initialQuery && !value) untrack(() => search.input())
  })
</script>

<div class="picker">
  {#if value}
    <div class="chosen">
      <div>
        <strong>{value.name}</strong>
        <span class="muted">{value.ticker ?? 'sans ticker'} · {value.market ?? value.mic ?? ''} · {value.currency ?? ''}</span>
      </div>
      <button type="button" class="link" onclick={() => (value = null)}>Changer</button>
    </div>
  {:else}
    <label class="field" for={id}>
      {label}
      <input
        {id}
        class="input"
        type="search"
        autocomplete="off"
        placeholder="Nom, ticker ou ISIN"
        bind:value={search.query}
        oninput={() => search.input()}
      />
    </label>
    {#if search.hits.length || search.online || search.active}
      <ul class="results" role="listbox" aria-label="Résultats">
        {#each search.hits as h (h.instrument_id)}
          <li>
            <button type="button" onclick={() => pick(h)}>
              <strong>{h.name}</strong>
              <span class="muted">{h.ticker ?? '—'} · {h.market ?? h.mic ?? ''}</span>
            </button>
          </li>
        {/each}
        {#if search.online}
          {#each search.online as o (o.candidate.symbol)}
            <li>
              <button type="button" disabled={search.busy} onclick={() => pickOnline(o)}>
                <strong>{o.candidate.name}</strong>
                <span class="muted">{o.candidate.symbol} · {o.candidate.exchange_label}{o.instrument_id ? ' · déjà au référentiel' : ''}</span>
              </button>
            </li>
          {:else}
            <li class="muted empty">Aucun résultat sur Internet.</li>
          {/each}
        {:else if search.active}
          <li>
            <button type="button" class="online" disabled={search.busy} onclick={() => search.searchOnline()}>
              {search.busy ? 'Recherche…' : `Chercher « ${search.trimmed} » sur Internet (Yahoo)`}
            </button>
          </li>
        {/if}
      </ul>
    {/if}
  {/if}
  {#if search.error}<p class="notice error">{search.error}</p>{/if}
</div>

<style>
  .picker {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .chosen {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-bg);
  }
  .chosen div {
    display: flex;
    flex-direction: column;
  }
  .chosen .muted,
  .results .muted {
    font-size: var(--text-xs);
  }
  .results {
    list-style: none;
    margin: 0;
    padding: 4px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    max-height: 240px;
    overflow-y: auto;
  }
  .results button {
    width: 100%;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    padding: 8px 10px;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: var(--color-text);
    text-align: left;
    cursor: pointer;
  }
  .results button:hover:not(:disabled) {
    background: var(--color-accent-soft);
  }
  .results .online {
    color: var(--color-accent-text);
    font-weight: 500;
  }
  .empty {
    padding: 8px 10px;
  }
  .link {
    border: 0;
    background: none;
    color: var(--color-accent-text);
    font-weight: 500;
    cursor: pointer;
  }
</style>
