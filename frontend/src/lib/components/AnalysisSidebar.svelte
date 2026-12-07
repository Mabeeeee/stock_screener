<script lang="ts">
  // Barre latérale de l'Analyse : recherche (référentiel local, puis Yahoo à la demande),
  // Mon portefeuille, Consultées récemment. Choisir une valeur change l'URL (#/analyse/42) :
  // la page note la consultation et recharge la liste.
  import type { OnlineHit, Sidebar, SidebarLine } from '../api'
  import { moveActive } from '../analysis'
  import { badge, fmt, formatPrice, toneOf } from '../format'
  import { analysisHref } from '../router.svelte'
  import { InstrumentSearch } from '../search.svelte'

  interface Props {
    data: Sidebar | null
    selectedId: number | null
    error?: string | null
    onclear: () => void
  }

  let { data, selectedId, error = null, onclear }: Props = $props()

  const search = new InstrumentSearch()
  const listId = 'analysis-search-results'
  let input = $state<HTMLInputElement>()
  /** Résultat surligné au clavier (-1 : le champ). */
  let active = $state(-1)

  /** Résultats navigables au clavier : référentiel local, puis Yahoo. */
  type Option =
    | { kind: 'local'; id: number; name: string; detail: string }
    | { kind: 'online'; hit: OnlineHit; name: string; detail: string }

  const options = $derived<Option[]>([
    ...search.hits.map((h) => ({
      kind: 'local' as const,
      id: h.instrument_id,
      name: h.name,
      detail: [h.ticker ?? '—', h.market ?? h.mic].filter(Boolean).join(' · '),
    })),
    ...(search.online ?? []).map((o) => ({
      kind: 'online' as const,
      hit: o,
      name: o.candidate.name,
      detail: `${o.candidate.symbol} · ${o.candidate.exchange_label}${o.instrument_id ? ' · déjà au référentiel' : ''}`,
    })),
  ])
  const open = $derived(search.active)

  function onInput() {
    active = -1
    search.input()
  }

  function go(id: number) {
    search.clear()
    active = -1
    window.location.hash = analysisHref(id)
  }

  async function choose(option: Option) {
    if (option.kind === 'local') return go(option.id)
    const added = await search.addOnline(option.hit)
    if (added) go(added.instrument_id)
  }

  function onKeydown(event: KeyboardEvent) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      active = moveActive(active, options.length, event.key)
    } else if (event.key === 'Enter') {
      event.preventDefault()
      const option = options[active] ?? options[0]
      if (option) choose(option)
      else if (search.active && !search.online && !search.busy) search.searchOnline()
    } else if (event.key === 'Escape' && search.query) {
      event.preventDefault()
      search.clear()
      active = -1
    }
  }

  function title(line: SidebarLine): string {
    return line.stale ? `${line.name} — cours en retard` : line.name
  }
</script>

{#snippet valueLine(line: SidebarLine)}
  <li>
    <a
      class="line"
      href={analysisHref(line.instrument_id)}
      aria-current={line.instrument_id === selectedId ? 'page' : undefined}
      title={title(line)}
    >
      <span class="badge" aria-hidden="true">{badge(line.ticker, line.name)}</span>
      <span class="who">
        <span class="name">{line.name}</span>
        <span class="muted small">{line.ticker ?? 'sans ticker'}</span>
      </span>
      <span class="quote">
        <span class="price">
          {formatPrice(line.price, line.currency)}
          {#if line.stale}<span class="stale" role="img" aria-label="cours en retard"></span>{/if}
        </span>
        {#if line.day_change_pct === null}
          <span class="muted small">—</span>
        {:else}
          <span class="small tone-{toneOf(line.day_change_pct)}">{fmt.signedPct(line.day_change_pct)}</span>
        {/if}
      </span>
    </a>
  </li>
{/snippet}

<aside class="sidebar" aria-label="Choix d'une valeur">
  <div class="search">
    <label class="visually-hidden" for="analysis-search">Rechercher une valeur</label>
    <span class="icon" aria-hidden="true">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path>
      </svg>
    </span>
    <input
      bind:this={input}
      id="analysis-search"
      class="input"
      type="search"
      autocomplete="off"
      spellcheck="false"
      placeholder="Nom, ticker ou ISIN"
      role="combobox"
      aria-expanded={open}
      aria-controls={listId}
      aria-autocomplete="list"
      aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
      bind:value={search.query}
      oninput={onInput}
      onkeydown={onKeydown}
    />
    {#if open}
      <div class="results">
        <ul id={listId} role="listbox" aria-label="Résultats">
          {#each options as option, i (option.kind === 'local' ? `l${option.id}` : `o${option.hit.candidate.symbol}`)}
            <li
              id="{listId}-{i}"
              role="option"
              aria-selected={i === active}
              class:active={i === active}
            >
              <button
                type="button"
                tabindex="-1"
                disabled={search.busy}
                onmousedown={(e) => e.preventDefault()}
                onclick={() => choose(option)}
              >
                <span class="name">{option.name}</span>
                <span class="muted small">{option.detail}</span>
              </button>
            </li>
          {/each}
        </ul>
        {#if search.online && search.online.length === 0}
          <p class="muted empty">Aucun résultat sur Internet.</p>
        {:else if !search.online}
          <button
            type="button"
            class="online"
            disabled={search.busy}
            onclick={() => {
              search.searchOnline()
              input?.focus()
            }}
          >
            {search.busy ? 'Recherche…' : `Chercher « ${search.trimmed} » sur Internet`}
          </button>
        {/if}
        {#if search.error}<p class="notice error">{search.error}</p>{/if}
      </div>
    {/if}
  </div>

  {#if error}<p class="notice error">{error}</p>{/if}

  <section aria-labelledby="sidebar-portfolio">
    <h2 id="sidebar-portfolio">Mon portefeuille</h2>
    {#if data === null}
      <p class="muted small hint">Chargement…</p>
    {:else if data.portfolio.length}
      <ul class="lines">
        {#each data.portfolio as line (line.instrument_id)}
          {@render valueLine(line)}
        {/each}
      </ul>
    {:else}
      <p class="muted small hint">Aucune position ouverte.</p>
    {/if}
  </section>

  <section aria-labelledby="sidebar-recent">
    <div class="head">
      <h2 id="sidebar-recent">Consultées récemment</h2>
      {#if data?.recent.length}
        <button type="button" class="link" onclick={onclear}>Effacer</button>
      {/if}
    </div>
    {#if data?.recent.length}
      <ul class="lines">
        {#each data.recent as line (line.instrument_id)}
          {@render valueLine(line)}
        {/each}
      </ul>
    {:else if data}
      <p class="muted small hint">Les valeurs ouvertes apparaîtront ici.</p>
    {/if}
  </section>
</aside>

<style>
  .sidebar {
    position: sticky;
    top: 24px;
    max-height: calc(100vh - 48px);
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 20px;
    padding: 16px;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-card);
  }

  /* Recherche */
  .search {
    position: relative;
  }
  .search .icon {
    position: absolute;
    left: 12px;
    top: 12px;
    color: var(--color-text-muted);
    pointer-events: none;
  }
  .search .input {
    padding-left: 36px;
  }
  .results {
    margin-top: 6px;
    padding: 4px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
  }
  .results ul {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 320px;
    overflow-y: auto;
  }
  .results li button,
  .online {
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
  .results li.active button,
  .results li button:hover:not(:disabled),
  .online:hover:not(:disabled) {
    background: var(--color-accent-soft);
  }
  .online {
    color: var(--color-accent-text);
    font-weight: 500;
  }
  .empty {
    padding: 8px 10px;
    font-size: var(--text-sm);
  }

  /* Sections */
  section {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  h2 {
    font-size: var(--text-xs);
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--color-text-muted);
    padding: 0 8px;
  }
  .hint {
    padding: 4px 8px;
  }
  .link {
    border: 0;
    background: none;
    padding: 0 8px;
    color: var(--color-accent-text);
    font-size: var(--text-xs);
    font-weight: 500;
    cursor: pointer;
  }

  /* Lignes de valeurs */
  .lines {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .line {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 8px;
    border-radius: var(--radius-sm);
    color: var(--color-text);
    text-decoration: none;
  }
  .line:hover {
    background: var(--color-bg);
    color: var(--color-text);
  }
  .line[aria-current='page'] {
    background: var(--color-accent-soft);
  }
  .line[aria-current='page'] .name {
    color: var(--color-accent-text);
  }
  .badge {
    flex: 0 0 32px;
    height: 32px;
    border-radius: var(--radius-sm);
    background: var(--color-chip-bg);
    color: var(--color-text-secondary);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 10px;
    font-weight: 700;
  }
  .who {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .name {
    font-weight: 600;
    font-size: var(--text-sm);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .quote {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    white-space: nowrap;
  }
  .price {
    font-size: var(--text-sm);
  }
  .small {
    font-size: var(--text-xs);
  }
  .stale {
    display: inline-block;
    width: 6px;
    height: 6px;
    margin-left: 4px;
    border-radius: 50%;
    background: var(--color-down);
    vertical-align: 1px;
  }
</style>
