<script lang="ts">
  // Choix d'une valeur : référentiel local à la frappe, puis Yahoo à la demande (une valeur
  // absente du référentiel y est ajoutée quand on la choisit).
  import { untrack } from 'svelte'
  import { api, type OnlineHit, type SearchHit } from '../api'

  interface Props {
    value: SearchHit | null
    label?: string
    /** Texte de départ (nom ou ISIN lu sur un avis). */
    initialQuery?: string
    onpick?: (hit: SearchHit) => void
  }

  let { value = $bindable(), label = 'Valeur', initialQuery = '', onpick }: Props = $props()

  // Texte de départ seulement : la saisie prend ensuite le relais
  let query = $state(untrack(() => initialQuery))
  let hits = $state<SearchHit[]>([])
  let online = $state<OnlineHit[] | null>(null)
  let busy = $state(false)
  let error = $state<string | null>(null)
  let timer: ReturnType<typeof setTimeout> | undefined
  const id = `vp-${Math.random().toString(36).slice(2, 8)}`

  function onInput() {
    online = null
    error = null
    clearTimeout(timer)
    const q = query.trim()
    if (q.length < 2) {
      hits = []
      return
    }
    timer = setTimeout(async () => {
      try {
        hits = await api.searchInstruments(q)
      } catch (e) {
        error = (e as Error).message
      }
    }, 200)
  }

  async function searchOnline() {
    busy = true
    error = null
    try {
      online = await api.searchOnline(query.trim())
    } catch (e) {
      error = (e as Error).message
    } finally {
      busy = false
    }
  }

  async function pickOnline(hit: OnlineHit) {
    busy = true
    error = null
    try {
      pick(await api.addFromOnline(hit))
    } catch (e) {
      error = (e as Error).message
    } finally {
      busy = false
    }
  }

  function pick(hit: SearchHit) {
    value = hit
    hits = []
    online = null
    query = ''
    onpick?.(hit)
  }

  $effect(() => {
    if (initialQuery && !value) onInput()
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
        bind:value={query}
        oninput={onInput}
      />
    </label>
    {#if hits.length || online || query.trim().length >= 2}
      <ul class="results" role="listbox" aria-label="Résultats">
        {#each hits as h (h.instrument_id)}
          <li>
            <button type="button" onclick={() => pick(h)}>
              <strong>{h.name}</strong>
              <span class="muted">{h.ticker ?? '—'} · {h.market ?? h.mic ?? ''}</span>
            </button>
          </li>
        {/each}
        {#if online}
          {#each online as o (o.candidate.symbol)}
            <li>
              <button type="button" disabled={busy} onclick={() => pickOnline(o)}>
                <strong>{o.candidate.name}</strong>
                <span class="muted">{o.candidate.symbol} · {o.candidate.exchange_label}{o.instrument_id ? ' · déjà au référentiel' : ''}</span>
              </button>
            </li>
          {:else}
            <li class="muted empty">Aucun résultat sur Internet.</li>
          {/each}
        {:else if query.trim().length >= 2}
          <li>
            <button type="button" class="online" disabled={busy} onclick={searchOnline}>
              {busy ? 'Recherche…' : `Chercher « ${query.trim()} » sur Internet (Yahoo)`}
            </button>
          </li>
        {/if}
      </ul>
    {/if}
  {/if}
  {#if error}<p class="notice error">{error}</p>{/if}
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
