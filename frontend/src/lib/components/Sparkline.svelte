<script lang="ts">
  interface Props {
    values: number[]
    /** Texte lu par les lecteurs d'écran, ex. « En hausse sur la journée ». */
    label: string
    width?: number
    height?: number
  }

  let { values, label, width = 120, height = 32 }: Props = $props()

  const PAD = 2

  const path = $derived.by(() => {
    if (values.length < 2) return ''
    const min = Math.min(...values)
    const max = Math.max(...values)
    const span = max - min || 1
    const step = (width - PAD * 2) / (values.length - 1)
    return values
      .map((v, i) => {
        const x = PAD + i * step
        const y = PAD + (1 - (v - min) / span) * (height - PAD * 2)
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`
      })
      .join(' ')
  })

  const up = $derived(values.length < 2 || values[values.length - 1] >= values[0])
</script>

<svg role="img" aria-label={label} {width} {height} viewBox="0 0 {width} {height}">
  <path
    d={path}
    fill="none"
    stroke={up ? 'var(--color-up)' : 'var(--color-down)'}
    stroke-width="1.75"
    stroke-linejoin="round"
    stroke-linecap="round"
  ></path>
</svg>

<style>
  svg {
    display: block;
    margin-left: auto;
  }
</style>
