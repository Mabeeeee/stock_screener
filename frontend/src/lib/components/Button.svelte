<script lang="ts">
  import type { Snippet } from 'svelte'
  import type { HTMLButtonAttributes } from 'svelte/elements'

  interface Props extends HTMLButtonAttributes {
    variant?: 'primary' | 'secondary' | 'danger'
    children: Snippet
  }

  let { variant = 'secondary', type = 'button', children, ...rest }: Props = $props()
</script>

<button {type} class={variant} {...rest}>{@render children()}</button>

<style>
  button {
    height: var(--touch-height);
    padding: 0 16px;
    border-radius: var(--radius-sm);
    font-weight: 500;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }
  .primary {
    padding: 0 18px;
    border: 0;
    background: var(--color-accent);
    color: #ffffff;
    font-weight: 600;
  }
  .primary:hover:not(:disabled) {
    background: var(--color-accent-text);
  }
  .secondary {
    border: 1px solid var(--color-border-control);
    background: var(--color-surface);
    color: var(--color-text);
  }
  .secondary:hover:not(:disabled) {
    background: var(--color-bg);
  }
  .danger {
    padding: 0 12px;
    border: 0;
    background: transparent;
    color: var(--color-down);
    font-weight: 600;
  }
  button:disabled {
    background: var(--color-border);
    color: var(--color-text-muted);
    cursor: not-allowed;
  }
</style>
