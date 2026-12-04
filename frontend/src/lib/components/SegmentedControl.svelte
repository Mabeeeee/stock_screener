<script lang="ts" generics="T extends string">
  interface Option {
    value: T
    label: string
  }

  interface Props {
    options: Option[]
    value: T
    label: string
    onchange?: (value: T) => void
  }

  let { options, value = $bindable(), label, onchange }: Props = $props()

  function pick(v: T) {
    value = v
    onchange?.(v)
  }
</script>

<div role="group" aria-label={label} class="segmented">
  {#each options as o (o.value)}
    <button type="button" aria-pressed={o.value === value} onclick={() => pick(o.value)}>
      {o.label}
    </button>
  {/each}
</div>

<style>
  .segmented {
    display: flex;
    gap: 2px;
    padding: 3px;
    background: var(--color-segment-bg);
    border-radius: var(--radius-md);
  }
  button {
    height: var(--control-height);
    padding: 0 14px;
    border: 0;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-secondary);
    font-weight: 500;
    white-space: nowrap;
    cursor: pointer;
  }
  button[aria-pressed='true'] {
    background: var(--color-surface);
    color: var(--color-text);
    font-weight: 600;
    box-shadow: var(--shadow-segment);
  }
</style>
