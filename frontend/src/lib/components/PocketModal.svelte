<script lang="ts">
  // « Nouvelle poche » / « Modifier la poche » : nom + valeurs (détenues à cocher, ou toute
  // autre valeur par la recherche, pour la suivre). Une valeur peut être dans plusieurs poches.
  import { untrack } from 'svelte'
  import { api, type PocketDetail, type PositionLine, type SearchHit } from '../api'
  import { modalChoices } from '../pockets'
  import Button from './Button.svelte'
  import Modal from './Modal.svelte'
  import ValuePicker from './ValuePicker.svelte'

  interface Props {
    open: boolean
    /** Poche à modifier ; null pour en créer une. */
    pocket: PocketDetail | null
    /** Positions détenues (proposées à cocher). */
    positions: PositionLine[]
    onsaved?: (pocketId: number) => void
    ondeleted?: () => void
  }

  let { open = $bindable(), pocket, positions, onsaved, ondeleted }: Props = $props()

  let name = $state('')
  let selected = $state<Set<number>>(new Set())
  /** Valeurs ajoutées par la recherche pendant cette édition. */
  let added = $state<{ instrument_id: number; name: string; ticker: string | null }[]>([])
  let picked = $state<SearchHit | null>(null)
  let saving = $state(false)
  let error = $state<string | null>(null)

  const editing = $derived(pocket !== null)
  const choices = $derived(modalChoices(positions, [...(pocket?.watch ?? []), ...added]))
  const canSave = $derived(name.trim().length > 0 && selected.size > 0 && !saving)

  // À chaque ouverture : partir de la poche (ou d'une poche vide)
  $effect(() => {
    if (!open) return
    untrack(() => {
      name = pocket?.name ?? ''
      selected = new Set(pocket?.instrument_ids ?? [])
      added = []
      picked = null
      error = null
    })
  })

  function toggle(id: number) {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    selected = next
  }

  function addValue(hit: SearchHit) {
    if (!choices.some((c) => c.instrument_id === hit.instrument_id)) {
      added = [...added, { instrument_id: hit.instrument_id, name: hit.name, ticker: hit.ticker }]
    }
    selected = new Set([...selected, hit.instrument_id])
    picked = null
  }

  async function save(event: SubmitEvent) {
    event.preventDefault()
    if (!canSave) return
    saving = true
    error = null
    const body = { name, instrument_ids: [...selected] }
    try {
      const saved = pocket ? await api.updatePocket(pocket.id, body) : await api.createPocket(body)
      open = false
      onsaved?.(saved.id)
    } catch (e) {
      error = (e as Error).message
    } finally {
      saving = false
    }
  }

  async function remove() {
    if (!pocket) return
    if (!confirm(`Supprimer la poche « ${pocket.name} » ? Tes transactions ne sont pas touchées.`)) {
      return
    }
    try {
      await api.deletePocket(pocket.id)
      open = false
      ondeleted?.()
    } catch (e) {
      error = (e as Error).message
    }
  }
</script>

<Modal
  bind:open
  title={editing ? 'Modifier la poche' : 'Nouvelle poche'}
  description="Donne un nom à ta thématique et choisis les valeurs qui la composent. Une action peut appartenir à plusieurs poches."
>
  <form id="pocket-form" class="form" onsubmit={save}>
    <label class="field">
      Nom de la poche
      <input class="input" bind:value={name} maxlength="60" placeholder="ex. Transition énergétique" />
    </label>

    <fieldset>
      <legend class="field">Valeurs ({selected.size} sélectionnée{selected.size > 1 ? 's' : ''})</legend>
      {#if choices.length}
        <div class="checks">
          {#each choices as c (c.instrument_id)}
            <label class="check">
              <input type="checkbox" checked={selected.has(c.instrument_id)} onchange={() => toggle(c.instrument_id)} />
              <span class="name">{c.name}</span>
              <span class="muted small">{c.held ? (c.ticker ?? '') : 'suivie'}</span>
            </label>
          {/each}
        </div>
      {:else}
        <p class="muted small">Aucune position détenue : ajoute des valeurs à suivre ci-dessous.</p>
      {/if}
    </fieldset>

    <ValuePicker bind:value={picked} label="Ajouter une autre valeur (à suivre)" onpick={addValue} />
    {#if error}<p class="notice error" role="alert">{error}</p>{/if}
  </form>

  {#snippet footer()}
    {#if editing}
      <Button variant="danger" onclick={remove}>Supprimer</Button>
    {/if}
    <span class="spacer"></span>
    <Button onclick={() => (open = false)}>Annuler</Button>
    <Button variant="primary" type="submit" form="pocket-form" disabled={!canSave}>
      {saving ? 'Enregistrement…' : editing ? 'Enregistrer' : 'Créer la poche'}
    </Button>
  {/snippet}
</Modal>

<style>
  .form {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  fieldset {
    margin: 0;
    padding: 0;
    border: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  legend {
    padding: 0;
    margin-bottom: 6px;
  }
  .checks {
    max-height: 300px;
    overflow-y: auto;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }
  .check {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: var(--touch-height);
    padding: 0 14px;
    border-bottom: 1px solid var(--color-border-subtle);
    cursor: pointer;
  }
  .check:last-child {
    border-bottom: 0;
  }
  .check input {
    width: 18px;
    height: 18px;
    margin: 0;
    accent-color: var(--color-accent);
  }
  .name {
    flex: 1;
    font-weight: 500;
  }
  .small {
    font-size: var(--text-xs);
  }
  .spacer {
    margin-right: auto;
  }
</style>
