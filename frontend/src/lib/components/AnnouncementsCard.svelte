<script lang="ts">
  // Annonces d'une valeur sur 6 mois : résultats, communiqués, presse, vie du titre,
  // déclarations des dirigeants. Voir docs/annonces.md.
  import { api, type Announcements } from '../api'
  import {
    applyFilter,
    CATEGORY_LABELS,
    dayAndTime,
    filterOptions,
    groupByMonth,
    insiderLine,
    insiderTone,
    paginate,
    type AnnouncementFilter,
  } from '../announcements'
  import { formatDateTime } from '../format'
  import Button from './Button.svelte'
  import Card from './Card.svelte'
  import SegmentedControl from './SegmentedControl.svelte'

  interface Props {
    instrumentId: number
  }

  let { instrumentId }: Props = $props()

  let data = $state<Announcements | null>(null)
  let loading = $state(false)
  let refreshing = $state(false)
  let error = $state<string | null>(null)
  let filter = $state<AnnouncementFilter>('ALL')
  let page = $state(1)
  let editing = $state(false)
  let draft = $state('')

  $effect(() => {
    const current = instrumentId
    data = null
    error = null
    editing = false
    page = 1
    loading = true
    api
      .announcements(current)
      .then((d) => {
        if (instrumentId === current) data = d
      })
      .catch((e: Error) => {
        if (instrumentId === current) error = e.message
      })
      .finally(() => {
        if (instrumentId === current) loading = false
      })
  })

  async function run(action: () => Promise<Announcements>) {
    const current = instrumentId
    refreshing = true
    error = null
    try {
      const d = await action()
      if (instrumentId === current) data = d
    } catch (e) {
      if (instrumentId === current) error = (e as Error).message
    } finally {
      refreshing = false
    }
  }

  const refresh = () => run(() => api.refreshAnnouncements(instrumentId))

  function startEdit() {
    draft = data?.press_name ?? ''
    editing = true
  }

  async function savePressName(name: string | null) {
    editing = false
    await run(() => api.setPressName(instrumentId, name))
  }

  const paged = $derived(paginate(data ? applyFilter(data.items, filter) : [], page))
  const shown = $derived(groupByMonth(paged.items))

  function setFilter(value: AnnouncementFilter) {
    filter = value
    page = 1
  }
  const failing = $derived(data?.sources.filter((s) => s.active && s.error) ?? [])
</script>

<Card title="Annonces" meta={data ? `${Math.round(data.window_days / 30)} derniers mois` : undefined}>
  {#snippet actions()}
    <Button onclick={refresh} disabled={refreshing || loading}>
      {refreshing ? 'Actualisation…' : 'Actualiser'}
    </Button>
  {/snippet}

  {#if loading && !data}
    <p class="muted state">Lecture des annonces (informations réglementées, presse, AMF)…</p>
  {:else if error && !data}
    <p class="warning state">Annonces indisponibles : {error}</p>
  {:else if data}
    <div class="filters">
      <SegmentedControl options={filterOptions(data)} bind:value={() => filter, setFilter} label="Type d'annonce" />
    </div>

    {#if failing.length}
      <p class="warning" role="status">
        {#each failing as s, i (s.key)}{i ? ' · ' : ''}{s.label} : dernière lecture en échec{/each}
        (cache affiché, nouvel essai dans 15 min ou avec « Actualiser »).
      </p>
    {/if}

    {#if shown.length === 0}
      <p class="muted state">Aucune annonce de ce type sur la période.</p>
    {:else}
      {#each shown as group (group.key)}
        <h3 class="month">{group.label}</h3>
        <ul class="list">
          {#each group.items as a (a.id)}
            {@const when = dayAndTime(a.published_at)}
            <li class="row">
              <span class="when"><span>{when.day}</span><span class="muted">{when.time}</span></span>
              <span class="cat cat-{a.category.toLowerCase()}">{CATEGORY_LABELS[a.category]}</span>
              <span class="body">
                {#if a.category === 'INSIDER'}
                  {#if a.insider}
                    <span class="title tone-{insiderTone(a.insider)}">{insiderLine(a.insider)}</span>
                    <span class="muted small">
                      {a.insider.person ?? 'Déclarant non lu'}
                      {#if a.url}· <a href={a.url} target="_blank" rel="noopener noreferrer">déclaration</a>{/if}
                    </span>
                  {:else}
                    <span class="title">{a.title}</span>
                    <span class="muted small">
                      {a.pending ? 'Détail lu à la prochaine actualisation' : 'Détail illisible'}
                      {#if a.url}· <a href={a.url} target="_blank" rel="noopener noreferrer">déclaration</a>{/if}
                    </span>
                  {/if}
                {:else}
                  {#if a.url}
                    <a class="title" href={a.url} target="_blank" rel="noopener noreferrer">{a.title}</a>
                  {:else}
                    <span class="title">{a.title}</span>
                  {/if}
                  <span class="muted small">
                    {a.publisher ?? a.subtype ?? ''}
                    {#if a.alt_url}· <a href={a.alt_url} target="_blank" rel="noopener noreferrer" title="Version anglaise">EN</a>{/if}
                  </span>
                {/if}
              </span>
            </li>
          {/each}
        </ul>
      {/each}
      {#if paged.pages > 1}
        <nav class="pager" aria-label="Pages d'annonces">
          <button type="button" class="link" disabled={paged.page <= 1} onclick={() => (page = paged.page - 1)}>‹ Plus récentes</button>
          <span class="muted">Page {paged.page} / {paged.pages}</span>
          <button type="button" class="link" disabled={paged.page >= paged.pages} onclick={() => (page = paged.page + 1)}>Plus anciennes ›</button>
        </nav>
      {/if}
    {/if}

    <div class="foot muted">
      <div>
        Presse : médias pour investisseurs, titres contenant
        {#if editing}
          <form
            class="press-form"
            onsubmit={(e) => {
              e.preventDefault()
              savePressName(draft)
            }}
          >
            <label class="visually-hidden" for="press-name">Nom recherché dans la presse</label>
            <input id="press-name" class="input" bind:value={draft} maxlength="80" />
            <button type="submit" class="link">Enregistrer</button>
            <button type="button" class="link" onclick={() => (editing = false)}>Annuler</button>
          </form>
        {:else}
          « {data.press_name} »
          <button type="button" class="link" onclick={startEdit}>Modifier</button>
          {#if data.press_name !== data.press_name_default}
            · <button type="button" class="link" onclick={() => savePressName(null)}>Revenir à « {data.press_name_default} »</button>
          {/if}
        {/if}
      </div>
      <p>
        Sources :
        {#each data.sources as s, i (s.key)}{i ? ' · ' : ''}<span class:warn={s.active && s.error} title={s.error ?? s.note ?? ''}>{s.label}{#if !s.active || s.note}
              ({s.note}){:else if s.fetched_at}
              (lu le {formatDateTime(s.fetched_at)}){/if}</span
          >{/each}.
        {#if data.amf_issuer}Société à l'AMF : {data.amf_issuer}.{/if}
      </p>
    </div>
  {/if}
</Card>

<style>
  .pager {
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 16px;
    margin-top: 16px;
    font-size: var(--text-sm);
  }
  .pager .link:disabled {
    color: var(--color-text-muted);
    cursor: default;
    text-decoration: none;
  }
  .state {
    padding: 24px 0;
  }
  .warning {
    margin: 8px 0;
    color: var(--color-down);
    font-size: var(--text-sm);
  }
  .filters {
    margin: 8px 0 4px;
    overflow-x: auto;
  }
  .month {
    margin: 20px 0 4px;
    font-size: var(--text-sm);
    font-weight: 600;
    color: var(--color-text-secondary);
  }
  .list {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .row {
    display: grid;
    grid-template-columns: 64px 104px 1fr;
    gap: 12px;
    align-items: start;
    padding: 10px 0;
    border-bottom: 1px solid var(--color-border-subtle);
  }
  .when {
    display: flex;
    flex-direction: column;
    font-size: var(--text-sm);
  }
  .cat {
    justify-self: start;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--color-chip-bg);
    font-size: var(--text-xs);
    font-weight: 500;
    white-space: nowrap;
  }
  .cat-results {
    background: var(--color-accent-soft);
    color: var(--color-accent-text);
  }
  .body {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }
  .title {
    font-weight: 500;
    color: var(--color-text);
    text-decoration: none;
  }
  a.title:hover {
    color: var(--color-accent-text);
    text-decoration: underline;
  }
  .small {
    font-size: var(--text-sm);
  }
  .foot {
    margin-top: 16px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: var(--text-sm);
  }
  .warn {
    color: var(--color-down);
  }
  .link {
    border: 0;
    padding: 0;
    background: none;
    font: inherit;
    color: var(--color-accent-text);
    cursor: pointer;
  }
  .link:hover {
    color: var(--color-accent-hover);
  }
  .press-form {
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }
  .press-form .input {
    width: 220px;
    height: 32px;
  }
</style>
