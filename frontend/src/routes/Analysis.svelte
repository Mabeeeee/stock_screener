<script lang="ts">
  // Analyse d'une action : barre latérale (recherche, Mon portefeuille, Consultées
  // récemment) et fiche de la valeur choisie (#/analyse/42). Voir docs/analyse.md.
  import { untrack } from 'svelte'
  import { api, type SheetResponse, type Sidebar } from '../lib/api'
  import { parseInstrumentId } from '../lib/analysis'
  import AnalysisSidebar from '../lib/components/AnalysisSidebar.svelte'
  import Card from '../lib/components/Card.svelte'
  import EmptyState from '../lib/components/EmptyState.svelte'
  import StockChartCard from '../lib/components/StockChartCard.svelte'
  import StockSheet from '../lib/components/StockSheet.svelte'
  import { router } from '../lib/router.svelte'
  import { serverStatus } from '../lib/status.svelte'

  /** Attente des cours d'une valeur tout juste ouverte : toutes les 2 s, 40 s au plus. */
  const LOADING_POLL_MS = 2_000
  const LOADING_MAX_POLLS = 20

  let sidebar = $state<Sidebar | null>(null)
  let sidebarError = $state<string | null>(null)
  let data = $state<SheetResponse | null>(null)
  let sheetError = $state<string | null>(null)
  let polls = $state(0)
  let chartCard = $state<StockChartCard>()
  let pollTimer: ReturnType<typeof setTimeout> | undefined

  const selectedId = $derived(parseInstrumentId(router.param))
  const sheet = $derived(data?.sheet.instrument_id === selectedId ? data.sheet : null)
  /** Valeur avec ticker, sans cours encore : le rafraîchissement est en train de la charger. */
  const loading = $derived(
    !!sheet &&
      !sheet.quote &&
      !!sheet.ticker &&
      !data?.price_error &&
      polls < LOADING_MAX_POLLS,
  )

  async function loadSidebar() {
    try {
      sidebar = await api.analysisSidebar()
      sidebarError = null
    } catch (e) {
      sidebarError = (e as Error).message
    }
  }

  async function loadSheet(id: number): Promise<boolean> {
    try {
      const response = await api.sheet(id)
      if (selectedId !== id) return false // une autre valeur a été choisie entre-temps
      data = response
      sheetError = null
      return true
    } catch (e) {
      if (selectedId === id) sheetError = (e as Error).message
      return false
    }
  }

  /** Recharge la fiche tant que ses cours ne sont pas arrivés. */
  function waitForPrices(id: number) {
    clearTimeout(pollTimer)
    if (!loading) return
    pollTimer = setTimeout(async () => {
      polls += 1
      if (selectedId !== id) return
      const had = !!sheet?.quote
      if ((await loadSheet(id)) && !had && sheet?.quote) {
        chartCard?.reload() // premiers cours : le graphique aussi
        await loadSidebar()
      }
      waitForPrices(id)
    }, LOADING_POLL_MS)
  }

  async function open(id: number | null) {
    clearTimeout(pollTimer)
    polls = 0
    sheetError = null
    if (id === null) return
    try {
      // D'abord noter la consultation : la valeur devient suivie et ses cours sont chargés
      await api.recordView(id)
    } catch (e) {
      sheetError = (e as Error).message
      return
    }
    if (await loadSheet(id)) waitForPrices(id)
    await loadSidebar()
  }

  // Valeur choisie : depuis l'URL (barre latérale, lien d'un tableau, retour arrière)
  $effect(() => {
    const id = selectedId
    untrack(() => open(id))
  })

  // Barre latérale au montage, même sans valeur choisie
  $effect(() => {
    untrack(() => {
      if (selectedId === null) loadSidebar()
    })
    return () => clearTimeout(pollTimer)
  })

  // Nouveaux cours (toutes les 5 min en séance) : fiche et liste
  let lastQuotes: string | null | undefined = undefined
  $effect(() => {
    const asOf = serverStatus.status?.quotes_as_of ?? null
    if (asOf === lastQuotes) return
    const first = lastQuotes === undefined
    lastQuotes = asOf
    if (first) return
    untrack(() => {
      loadSidebar()
      if (selectedId !== null) loadSheet(selectedId)
    })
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
    {#if selectedId === null}
      <Card label="Analyse d'une action">
        <EmptyState
          title="Choisis une valeur"
          text="Cherche une action par son nom, son ticker ou son ISIN, ou ouvre une ligne de ton portefeuille dans la liste de gauche."
        />
      </Card>
    {:else if sheetError}
      <Card label="Analyse d'une action">
        <EmptyState title="Valeur introuvable" text={sheetError} />
      </Card>
    {:else if sheet}
      <StockSheet {sheet} {loading} priceError={data?.price_error ?? null} />
      {#key sheet.instrument_id}
        <StockChartCard bind:this={chartCard} instrumentId={sheet.instrument_id} name={sheet.name} />
      {/key}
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
  .loading {
    padding: 24px 0;
  }
</style>
