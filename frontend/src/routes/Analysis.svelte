<script lang="ts">
  // Analyse d'une action : barre latérale (recherche, Mon portefeuille, Consultées
  // récemment) et fiche de la valeur choisie (#/analyse/42). Voir docs/analyse.md.
  import { untrack } from 'svelte'
  import { api, type SearchHit, type Sidebar } from '../lib/api'
  import { parseInstrumentId } from '../lib/analysis'
  import AnalysisSidebar from '../lib/components/AnalysisSidebar.svelte'
  import Card from '../lib/components/Card.svelte'
  import EmptyState from '../lib/components/EmptyState.svelte'
  import { router } from '../lib/router.svelte'
  import { serverStatus } from '../lib/status.svelte'

  let sidebar = $state<Sidebar | null>(null)
  let sidebarError = $state<string | null>(null)
  let value = $state<SearchHit | null>(null)
  let valueError = $state<string | null>(null)

  const selectedId = $derived(parseInstrumentId(router.param))

  async function loadSidebar() {
    try {
      sidebar = await api.analysisSidebar()
      sidebarError = null
    } catch (e) {
      sidebarError = (e as Error).message
    }
  }

  async function open(id: number | null) {
    valueError = null
    if (id === null) {
      value = null
      return
    }
    if (value?.instrument_id !== id) value = null
    try {
      const hit = await api.instrument(id)
      if (selectedId !== id) return // une autre valeur a été choisie entre-temps
      value = hit
      await api.recordView(id)
    } catch (e) {
      valueError = (e as Error).message
    }
    await loadSidebar()
  }

  // Valeur choisie : depuis l'URL (barre latérale, lien d'un tableau, retour arrière)
  $effect(() => {
    const id = selectedId
    untrack(() => open(id))
  })

  // Nouveaux cours (toutes les 5 min en séance) : cours et variations de la liste
  let lastQuotes: string | null | undefined = undefined
  $effect(() => {
    const asOf = serverStatus.status?.quotes_as_of ?? null
    if (asOf === lastQuotes) return
    const first = lastQuotes === undefined
    lastQuotes = asOf
    if (!first) untrack(() => loadSidebar())
  })

  async function clearRecent() {
    try {
      await api.clearRecent()
    } catch (e) {
      sidebarError = (e as Error).message
    }
    await loadSidebar()
  }
</script>

<div class="analysis">
  <AnalysisSidebar data={sidebar} {selectedId} error={sidebarError} onclear={clearRecent} />

  <div class="sheet">
    {#if valueError}
      <Card label="Analyse d'une action">
        <EmptyState title="Valeur introuvable" text={valueError} />
      </Card>
    {:else if selectedId === null}
      <Card label="Analyse d'une action">
        <EmptyState
          title="Choisis une valeur"
          text="Cherche une action par son nom, son ticker ou son ISIN, ou ouvre une ligne de ton portefeuille dans la liste de gauche."
        />
      </Card>
    {:else if value}
      <Card label="Fiche de {value.name}">
        <header class="identity">
          <h1>{value.name}</h1>
          <p class="muted">
            {[value.ticker ?? 'sans ticker', value.market ?? value.mic, value.currency, value.isin]
              .filter(Boolean)
              .join(' · ')}
          </p>
        </header>
        <EmptyState
          title="Fiche en préparation"
          text="Cours, variation du jour et indicateurs arrivent à l'étape suivante ; puis le graphique en chandeliers."
        />
      </Card>
    {:else}
      <Card label="Analyse d'une action">
        <p class="muted loading">Chargement…</p>
      </Card>
    {/if}
  </div>
</div>

<style>
  .analysis {
    display: grid;
    grid-template-columns: 300px minmax(0, 1fr);
    gap: 24px;
    align-items: start;
  }
  .sheet {
    display: flex;
    flex-direction: column;
    gap: 24px;
    min-width: 0;
  }
  .identity {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  h1 {
    font-size: 24px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  .loading {
    padding: 24px 0;
  }
</style>
