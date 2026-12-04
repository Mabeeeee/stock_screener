<script lang="ts">
  import type { Snippet } from 'svelte'

  interface Props {
    open: boolean
    title: string
    description?: string
    children: Snippet
    /** Boutons d'action en pied de fenêtre. */
    footer?: Snippet
    onclose?: () => void
  }

  let { open = $bindable(), title, description, children, footer, onclose }: Props = $props()

  let dialog: HTMLDialogElement
  const titleId = `modal-${Math.random().toString(36).slice(2, 8)}`

  // <dialog> natif : piège à focus, touche Échap et fond inerte fournis par le navigateur.
  $effect(() => {
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  })

  function handleClose() {
    open = false
    onclose?.()
  }
</script>

<dialog
  bind:this={dialog}
  aria-labelledby={titleId}
  onclose={handleClose}
  onclick={(e) => e.target === dialog && dialog.close()}
>
  <div class="body">
    <div class="intro">
      <h2 id={titleId}>{title}</h2>
      {#if description}<p class="muted">{description}</p>{/if}
    </div>
    {@render children()}
    {#if footer}<div class="footer">{@render footer()}</div>{/if}
  </div>
</dialog>

<style>
  dialog {
    width: calc(100% - 48px);
    max-width: 520px;
    margin: 120px auto auto;
    padding: 0;
    border: 0;
    border-radius: var(--radius-dialog);
    box-shadow: var(--shadow-dialog);
    background: var(--color-surface);
    color: var(--color-text);
  }
  dialog::backdrop {
    background: var(--color-overlay);
  }
  .body {
    padding: 28px;
    display: flex;
    flex-direction: column;
    gap: 20px;
  }
  .intro {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  h2 {
    font-size: 20px;
    font-weight: 700;
  }
  .intro p {
    font-size: var(--text-sm);
  }
  .footer {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 10px;
  }
</style>
