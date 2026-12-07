<script lang="ts">
  // Recherche avancée (phase 5). On y arrive déjà depuis la fiche de l'Analyse
  // (#/recherche/42) : la valeur est rappelée, avec un retour vers sa fiche.
  import { api, type SearchHit } from '../lib/api'
  import { parseInstrumentId } from '../lib/analysis'
  import Card from '../lib/components/Card.svelte'
  import EmptyState from '../lib/components/EmptyState.svelte'
  import { analysisHref, router } from '../lib/router.svelte'

  let value = $state<SearchHit | null>(null)
  const id = $derived(parseInstrumentId(router.param))

  $effect(() => {
    const current = id
    value = null
    if (current === null) return
    api
      .instrument(current)
      .then((hit) => {
        if (id === current) value = hit
      })
      .catch(() => {})
  })
</script>

<Card label="Recherche avancée">
  <EmptyState
    title={value ? `Recherche avancée · ${value.name}` : 'Recherche avancée'}
    text="Santé financière et annonces arrivent en phase 5."
  >
    {#if value}<a href={analysisHref(value.instrument_id)}>Retour à la fiche de {value.name}</a>{/if}
  </EmptyState>
</Card>
