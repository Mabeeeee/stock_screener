<script lang="ts">
  import AppHeader from './lib/components/AppHeader.svelte'
  import { router } from './lib/router.svelte'
  import Analysis from './routes/Analysis.svelte'
  import Components from './routes/Components.svelte'
  import Import from './routes/Import.svelte'
  import Overview from './routes/Overview.svelte'
  import Pockets from './routes/Pockets.svelte'
  import Research from './routes/Research.svelte'

  const pages = {
    overview: Overview,
    pockets: Pockets,
    analysis: Analysis,
    research: Research,
    import: Import,
    components: Components,
  }

  const Page = $derived(pages[router.route.id])

  $effect(() => {
    document.title = `${router.route.label} · Portefeuille`
  })
</script>

<AppHeader />

<main>
  <Page />
</main>

<style>
  main {
    max-width: var(--content-max-width);
    margin: 0 auto;
    padding: 32px;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }
</style>
