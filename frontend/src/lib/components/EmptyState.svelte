<script lang="ts">
  import type { Snippet } from 'svelte'

  interface Props {
    title: string
    text?: string
    children?: Snippet
  }

  let { title, text, children }: Props = $props()
</script>

<div class="empty">
  <h2>{title}</h2>
  {#if text}<p class="muted">{text}</p>{/if}
  {#if children}{@render children()}{/if}
</div>

<style>
  .empty {
    padding: 48px 24px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    text-align: center;
  }
  h2 {
    font-size: 18px;
    font-weight: 600;
  }
  p {
    max-width: 480px;
  }
</style>
