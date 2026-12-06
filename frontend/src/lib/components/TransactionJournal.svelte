<script lang="ts">
  // Journal des transactions, du plus récent au plus ancien. Une transaction ne se modifie
  // pas : on la supprime puis on la ressaisit (ou on réimporte l'avis).
  import { api, type Trade } from '../api'
  import { formatDate, formatDateTime, frDecimal } from '../format'

  interface Props {
    trades: Trade[]
    ondeleted?: () => void
  }

  let { trades, ondeleted }: Props = $props()
  let error = $state<string | null>(null)

  const KIND = { OPENING: 'Ouverture', BUY: 'Achat', SELL: 'Vente' }

  function when(t: Trade): string {
    if (t.kind === 'OPENING') return t.date_known ? formatDate(t.executed_at) : 'Sans date'
    return t.time_known ? formatDateTime(t.executed_at) : formatDate(t.executed_at)
  }

  async function remove(t: Trade) {
    const what = `${KIND[t.kind]} de ${frDecimal(t.quantity)} ${t.instrument_name}`
    const again = t.source === 'FORTUNEO_PDF' ? ' Elle reviendra si tu réimportes son avis.' : ''
    if (!confirm(`Supprimer « ${what} » ?${again}`)) return
    try {
      await api.deleteTrade(t.id)
      ondeleted?.()
    } catch (e) {
      error = (e as Error).message
    }
  }
</script>

{#if error}<p class="notice error" role="alert">{error}</p>{/if}
<div class="data-table-wrap">
  <table class="data-table">
    <thead>
      <tr>
        <th scope="col">Valeur</th>
        <th scope="col">Opération</th>
        <th scope="col">Date</th>
        <th scope="col">Quantité</th>
        <th scope="col">Cours</th>
        <th scope="col">Frais</th>
        <th scope="col">Net</th>
        <th scope="col">Source</th>
        <th scope="col"><span class="visually-hidden">Actions</span></th>
      </tr>
    </thead>
    <tbody>
      {#each trades as t (t.id)}
        <tr>
          <th scope="row" class="strong">
            {t.instrument_name}
            {#if t.note}<span class="muted note">{t.note}</span>{/if}
          </th>
          <td>{KIND[t.kind]}</td>
          <td>{when(t)}</td>
          <td>{frDecimal(t.quantity)}</td>
          <td>
            {frDecimal(t.price)}
            {t.kind === 'OPENING' ? '€ (PRU)' : t.currency === 'EUR' ? '€' : t.currency}
          </td>
          <td>{frDecimal(t.fees_eur, 2)} €</td>
          <td class={t.kind === 'SELL' ? 'tone-up' : ''}>{frDecimal(t.net_eur, 2)} €</td>
          <td class="muted">{t.source === 'FORTUNEO_PDF' ? 'Avis' : 'Saisie'}</td>
          <td><button type="button" class="delete" onclick={() => remove(t)}>Supprimer</button></td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .note {
    display: block;
    font-weight: 400;
    font-size: var(--text-xs);
  }
  .delete {
    border: 0;
    background: none;
    color: var(--color-down);
    font-size: var(--text-sm);
    cursor: pointer;
  }
</style>
