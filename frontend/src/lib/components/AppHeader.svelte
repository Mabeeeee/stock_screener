<script lang="ts">
  import { api, type Status } from '../api'
  import { formatDateTime } from '../format'
  import { href, router, routes } from '../router.svelte'

  let status = $state<Status | null>(null)
  let offline = $state(false)

  $effect(() => {
    api
      .status()
      .then((s) => (status = s))
      .catch(() => (offline = true))
  })

  const quotesLabel = $derived.by(() => {
    if (offline) return 'Serveur local injoignable'
    if (!status) return ''
    if (!status.quotes_as_of) return 'Aucun cours chargé'
    return `Cours au ${formatDateTime(status.quotes_as_of)}`
  })
</script>

<header class="header">
  <div class="inner">
    <div class="brand">
      <svg
        width="24"
        height="24"
        viewBox="0 0 24 24"
        fill="none"
        stroke="var(--color-accent)"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M3 17l5-5 4 4 8-9"></path>
        <path d="M14 7h6v6"></path>
      </svg>
      <span>Portefeuille</span>
    </div>

    <nav aria-label="Onglets" class="tabs">
      {#each routes.filter((r) => r.inNav) as r (r.id)}
        <a
          href={href(r.path)}
          class="tab"
          aria-current={router.route.id === r.id ? 'page' : undefined}>{r.label}</a
        >
      {/each}
    </nav>

    <div class="status" class:tone-down={offline} aria-live="polite">{quotesLabel}</div>
  </div>
</header>

<style>
  .header {
    background: var(--color-surface);
    border-bottom: 1px solid var(--color-border);
  }
  .inner {
    max-width: var(--content-max-width);
    margin: 0 auto;
    padding: 0 32px;
    min-height: 64px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px 32px;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 10px;
    font-weight: 700;
    font-size: 16px;
    letter-spacing: -0.01em;
  }
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }
  .tab {
    display: inline-flex;
    align-items: center;
    height: var(--control-height);
    padding: 0 14px;
    border-radius: var(--radius-sm);
    color: var(--color-text-secondary);
    font-weight: 500;
    text-decoration: none;
  }
  .tab:hover {
    background: var(--color-bg);
    color: var(--color-text);
  }
  .tab[aria-current='page'] {
    background: var(--color-accent-soft);
    color: var(--color-accent-text);
    font-weight: 600;
  }
  .status {
    margin-left: auto;
    font-size: var(--text-sm);
    color: var(--color-text-muted);
  }
  .status.tone-down {
    color: var(--color-down);
  }
</style>
