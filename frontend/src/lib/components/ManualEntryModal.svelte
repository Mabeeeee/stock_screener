<script lang="ts">
  // « Importer manuellement une valeur » : position d'ouverture (quantité + PRU), ou une
  // transaction d'achat / de vente pour compléter l'historique sans avis.
  import { api, type Account, type AccountKind, type SearchHit, type Written } from '../api'
  import { majorCurrency, parisIso, parisToday, toDecimal } from '../format'
  import Button from './Button.svelte'
  import Modal from './Modal.svelte'
  import SegmentedControl from './SegmentedControl.svelte'
  import ValuePicker from './ValuePicker.svelte'

  interface Props {
    open: boolean
    onsaved?: (written: Written) => void
  }

  let { open = $bindable(), onsaved }: Props = $props()

  type Mode = 'opening' | 'trade'
  const NEW_ACCOUNT = -1

  let mode = $state<Mode>('opening')
  let value = $state<SearchHit | null>(null)
  let accounts = $state<Account[]>([])
  let accountId = $state<number>(NEW_ACCOUNT)
  let newNumber = $state('')
  let newKind = $state<AccountKind>('PEA')

  let quantity = $state('')
  let pru = $state('')
  let openedOn = $state('')

  let side = $state<'BUY' | 'SELL'>('BUY')
  let day = $state(parisToday())
  let time = $state('')
  let price = $state('')
  let fees = $state('')
  let fxRate = $state('')
  let net = $state('')
  let note = $state('')
  let pockets = $state<{ id: number; name: string }[]>([])
  let pocketIds = $state<Set<number>>(new Set())

  let saving = $state(false)
  let error = $state<string | null>(null)

  const currency = $derived(majorCurrency(value?.currency ?? null))
  const needsFx = $derived(mode === 'trade' && currency !== 'EUR')

  $effect(() => {
    if (!open) return
    api
      .accounts()
      .then((list) => {
        accounts = list
        if (list.length && accountId === NEW_ACCOUNT) accountId = list[0].id
      })
      .catch((e) => (error = (e as Error).message))
    api
      .pocketNames()
      .then((list) => (pockets = list))
      .catch(() => (pockets = []))
  })

  function togglePocket(id: number) {
    const next = new Set(pocketIds)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    pocketIds = next
  }

  function reset() {
    value = null
    quantity = pru = openedOn = time = price = fees = fxRate = net = note = ''
    pocketIds = new Set()
    error = null
  }

  async function ensureAccount(): Promise<number> {
    if (accountId !== NEW_ACCOUNT) return accountId
    const account = await api.createAccount({ number: newNumber, kind: newKind })
    accounts = [...accounts, account]
    accountId = account.id
    return account.id
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault()
    if (!value) {
      error = 'Choisis une valeur'
      return
    }
    saving = true
    error = null
    try {
      const account_id = await ensureAccount()
      const written =
        mode === 'opening'
          ? await api.createOpening({
              account_id,
              instrument_id: value.instrument_id,
              quantity: toDecimal(quantity),
              pru_eur: toDecimal(pru),
              opened_on: openedOn || null,
              note: note || null,
            })
          : await api.createTrade({
              account_id,
              instrument_id: value.instrument_id,
              kind: side,
              executed_at: parisIso(day, time || '12:00'),
              quantity: toDecimal(quantity),
              price: toDecimal(price),
              fees_eur: fees ? toDecimal(fees) : '0',
              fx_rate: needsFx ? toDecimal(fxRate) : null,
              net_eur: net ? toDecimal(net) : null,
              note: note || null,
            })
      // La valeur rejoint les poches cochées (sans effet si elle y est déjà)
      await Promise.all(
        [...pocketIds].map((id) => api.addPocketMember(id, written.trade.instrument_id)),
      )
      onsaved?.(written)
      reset()
      open = false
    } catch (e) {
      error = (e as Error).message
    } finally {
      saving = false
    }
  }
</script>

<Modal
  bind:open
  title="Importer manuellement une valeur"
  description="Pour l'historique sans avis : une position à son PRU, ou une transaction."
  onclose={() => (error = null)}
>
  <form id="manual-entry" onsubmit={submit} class="form">
    <SegmentedControl
      label="Type de saisie"
      bind:value={mode}
      options={[
        { value: 'opening', label: 'Position (quantité + PRU)' },
        { value: 'trade', label: 'Achat ou vente' },
      ]}
    />

    <ValuePicker bind:value />

    <div class="form-grid">
      <label class="field wide">
        Compte
        <select class="input" bind:value={accountId}>
          {#each accounts as a (a.id)}
            <option value={a.id}>{a.label} · n° {a.number}</option>
          {/each}
          <option value={NEW_ACCOUNT}>Nouveau compte…</option>
        </select>
      </label>
      {#if accountId === NEW_ACCOUNT}
        <label class="field">
          Numéro du compte
          <input class="input" required bind:value={newNumber} placeholder="Tel qu'il figure sur tes avis" />
        </label>
        <label class="field">
          Type
          <select class="input" bind:value={newKind}>
            <option value="PEA">PEA</option>
            <option value="CTO">Compte-titres (CTO)</option>
          </select>
        </label>
      {/if}

      {#if mode === 'opening'}
        <label class="field">
          Quantité
          <input class="input" required inputmode="decimal" bind:value={quantity} />
        </label>
        <label class="field">
          PRU frais inclus (€)
          <input class="input" required inputmode="decimal" bind:value={pru} placeholder="Comme sur Fortuneo" />
        </label>
        <label class="field wide">
          Date d'ouverture <span class="hint">facultative</span>
          <input class="input" type="date" max={parisToday()} bind:value={openedOn} />
          <span class="hint">
            Sans date, la position entre au cours du jour : pas de courbe de performance avant
            aujourd'hui, mais aucun faux gain non plus.
          </span>
        </label>
      {:else}
        <div class="wide">
          <SegmentedControl
            label="Sens"
            bind:value={side}
            options={[
              { value: 'BUY', label: 'Achat' },
              { value: 'SELL', label: 'Vente' },
            ]}
          />
        </div>
        <label class="field">
          Date
          <input class="input" type="date" required max={parisToday()} bind:value={day} />
        </label>
        <label class="field">
          Heure (Paris) <span class="hint">facultative</span>
          <input class="input" type="time" step="1" bind:value={time} />
        </label>
        <label class="field">
          Quantité
          <input class="input" required inputmode="decimal" bind:value={quantity} />
        </label>
        <label class="field">
          Cours ({value?.currency ?? 'devise de cotation'})
          <input class="input" required inputmode="decimal" bind:value={price} />
        </label>
        <label class="field">
          Frais (€)
          <input class="input" inputmode="decimal" bind:value={fees} placeholder="0" />
        </label>
        {#if needsFx}
          <label class="field">
            Taux de change ({currency} pour 1 €)
            <input class="input" required inputmode="decimal" bind:value={fxRate} />
          </label>
        {/if}
        <label class="field wide">
          Montant net de l'avis (€) <span class="hint">facultatif : sinon calculé, et c'est lui qui fait foi</span>
          <input class="input" inputmode="decimal" bind:value={net} />
        </label>
      {/if}

      {#if pockets.length}
        <fieldset class="field wide pockets">
          <legend>Poches <span class="hint">facultatif</span></legend>
          <div class="chips">
            {#each pockets as p (p.id)}
              <label class="chip">
                <input type="checkbox" checked={pocketIds.has(p.id)} onchange={() => togglePocket(p.id)} />
                {p.name}
              </label>
            {/each}
          </div>
        </fieldset>
      {/if}

      <label class="field wide">
        Note <span class="hint">facultative</span>
        <input class="input" bind:value={note} />
      </label>
    </div>
    {#if error}<p class="notice error" role="alert">{error}</p>{/if}
  </form>

  {#snippet footer()}
    <Button onclick={() => (open = false)}>Annuler</Button>
    <Button variant="primary" type="submit" form="manual-entry" disabled={saving}>
      {saving ? 'Enregistrement…' : 'Enregistrer'}
    </Button>
  {/snippet}
</Modal>

<style>
  .pockets {
    margin: 0;
    padding: 0;
    border: 0;
  }
  .pockets legend {
    padding: 0;
    margin-bottom: 6px;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 32px;
    padding: 0 10px;
    border: 1px solid var(--color-border-control);
    border-radius: 999px;
    font-weight: 500;
    color: var(--color-text);
    cursor: pointer;
  }
  .chip input {
    margin: 0;
    accent-color: var(--color-accent);
  }
  .form {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
</style>
