<script lang="ts">
  import type { Snippet } from 'svelte'

  interface Props {
    /** Libellé accessible de la section (si pas de titre visible). */
    label?: string
    /** Titre visible (h2) ; `meta` s'affiche à côté, `actions` à droite. */
    title?: string
    meta?: string
    actions?: Snippet
    children: Snippet
  }

  let { label, title, meta, actions, children }: Props = $props()
</script>

<section class="card" aria-label={title ? undefined : label}>
  {#if title || actions}
    <div class="head">
      {#if title}<h2>{title}</h2>{/if}
      {#if meta}<span class="muted meta">{meta}</span>{/if}
      {#if actions}<div class="actions">{@render actions()}</div>{/if}
    </div>
  {/if}
  {@render children()}
</section>

<style>
  .card {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-card);
    padding: 24px 28px;
  }
  .head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
    margin-bottom: 8px;
  }
  h2 {
    font-size: 18px;
    font-weight: 600;
  }
  .meta {
    font-size: var(--text-sm);
  }
  .actions {
    margin-left: auto;
    display: flex;
    align-items: center;
    gap: 8px;
  }
</style>
