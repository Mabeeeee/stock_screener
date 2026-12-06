<script lang="ts">
  import { api, type Status } from '../api'
  import { formatDateTime } from '../format'
  import { href, router, routes } from '../router.svelte'

  // Interroge l'état toutes les 60 s ; toutes les 3 s pendant une mise à jour des cours.
  const POLL_MS = 60_000
  const POLL_REFRESHING_MS = 3_000

  let status = $state<Status | null>(null)
  let offline = $state(false)
  let requested = $state(false) // clic en attente de la réponse du serveur

  const refreshing = $derived(requested || (status?.prices_refreshing ?? false))

  let timer: ReturnType<typeof setTimeout> | undefined

  async function poll() {
    clearTimeout(timer)
    try {
      status = await api.status()
      offline = false
    } catch {
      offline = true
    }
    timer = setTimeout(poll, status?.prices_refreshing ? POLL_REFRESHING_MS : POLL_MS)
  }

  async function refresh() {
    requested = true
    try {
      await api.refreshPrices()
    } catch {
      // serveur injoignable : poll() l'affichera
    } finally {
      requested = false
    }
    await poll()
  }

  $effect(() => {
    poll()
    return () => clearTimeout(timer)
  })

  const quotesLabel = $derived.by(() => {
    if (offline) return 'Serveur local injoignable'
    if (!status) return ''
    if (refreshing) return 'Mise à jour des cours…'
    if (!status.quotes_as_of) return 'Aucun cours chargé'
    return `Cours au ${formatDateTime(status.quotes_as_of)}`
  })
  const failed = $derived(offline || (!refreshing && !!status?.prices_error))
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

    <div class="status" class:tone-down={failed}>
      <span
        aria-live="polite"
        title={failed && status?.prices_error ? `Mise à jour impossible : ${status.prices_error}` : undefined}
        >{quotesLabel}{#if failed && !offline}&nbsp;· mise à jour impossible{/if}</span
      >
      <button
        type="button"
        class="refresh"
        class:spinning={refreshing}
        onclick={refresh}
        disabled={refreshing || offline}
        aria-label="Actualiser les cours"
        title="Actualiser les cours"
      >
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M21 12a9 9 0 1 1-2.64-6.36"></path>
          <path d="M21 3v6h-6"></path>
        </svg>
      </button>
    </div>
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
  .status {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .status.tone-down {
    color: var(--color-down);
  }
  .refresh {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    padding: 0;
    border: 0;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-muted);
    cursor: pointer;
  }
  .refresh:hover:not(:disabled) {
    background: var(--color-bg);
    color: var(--color-text);
  }
  .refresh:disabled {
    cursor: default;
  }
  .refresh.spinning svg {
    animation: spin 1s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .refresh.spinning svg {
      animation: none;
    }
  }
</style>
