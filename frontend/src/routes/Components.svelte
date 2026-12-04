<script lang="ts">
  // Catalogue des composants (accessible via #/composants), avec des données d'exemple.
  import Button from '../lib/components/Button.svelte'
  import Card from '../lib/components/Card.svelte'
  import Kpi from '../lib/components/Kpi.svelte'
  import Modal from '../lib/components/Modal.svelte'
  import SegmentedControl from '../lib/components/SegmentedControl.svelte'
  import Sparkline from '../lib/components/Sparkline.svelte'
  import { fmt, toneOf } from '../lib/format'

  let unit = $state<'pct' | 'eur'>('pct')
  let trend = $state<'day' | 'month'>('day')
  let modalOpen = $state(false)
  let pocketName = $state('')

  const sampleUp = [10, 10.4, 10.2, 10.9, 11.1, 10.8, 11.6, 12.0]
  const sampleDown = [12, 11.8, 12.1, 11.4, 11.2, 11.5, 10.9, 10.6]
  const rows = [
    { id: 'EX1', name: 'Exemple A', qty: 40, pru: 100, price: 131.2, values: sampleUp },
    { id: 'EX2', name: 'Exemple B', qty: 60, pru: 56.4, price: 54.1, values: sampleDown },
  ]
</script>

<p class="muted">Catalogue des composants — données d'exemple, pour le développement.</p>

<Card label="Synthèse">
  <div class="kpis">
    <Kpi label="Valeur du portefeuille" value={fmt.eur2(43210.55)} size="lg" />
    <Kpi
      label="Plus-value latente"
      value={unit === 'pct' ? fmt.signedPct(0.1234) : fmt.signedEur(4751)}
      detail={fmt.signedPct(0.1234)}
      tone={toneOf(1)}
    />
    <Kpi label="Variation · 1 mois" value={fmt.signedPct(-0.0123)} tone={toneOf(-1)} />
    <div class="push">
      <SegmentedControl
        label="Unité"
        bind:value={unit}
        options={[
          { value: 'pct', label: 'en %' },
          { value: 'eur', label: 'en euros' },
        ]}
      />
    </div>
  </div>
</Card>

<Card title="Positions" meta="{rows.length} valeurs">
  {#snippet actions()}
    <span class="muted small">Tendance</span>
    <SegmentedControl
      label="Mini-graphique"
      bind:value={trend}
      options={[
        { value: 'day', label: 'Jour' },
        { value: 'month', label: 'Mois' },
      ]}
    />
  {/snippet}
  <div class="data-table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th scope="col">Action</th>
          <th scope="col">Qté</th>
          <th scope="col">PRU</th>
          <th scope="col">Cours</th>
          <th scope="col">Valeur</th>
          <th scope="col">Perf. totale</th>
          <th scope="col">{trend === 'day' ? 'Tendance jour' : 'Tendance mois'}</th>
        </tr>
      </thead>
      <tbody>
        {#each rows as r (r.id)}
          {@const perf = r.price / r.pru - 1}
          <tr>
            <th scope="row" class="strong">{r.name}</th>
            <td>{fmt.int(r.qty)}</td>
            <td>{fmt.eur2(r.pru)}</td>
            <td>{fmt.eur2(r.price)}</td>
            <td class="strong">{fmt.eur0(r.qty * r.price)}</td>
            <td class="strong" class:tone-up={perf >= 0} class:tone-down={perf < 0}>
              {fmt.signedPct(perf)}
            </td>
            <td><Sparkline values={r.values} label="Tendance de {r.name}" /></td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
</Card>

<Card title="Boutons et fenêtre modale">
  <div class="row">
    <Button variant="primary" onclick={() => (modalOpen = true)}>Nouvelle poche</Button>
    <Button>Annuler</Button>
    <Button variant="danger">Supprimer</Button>
    <Button variant="primary" disabled>Désactivé</Button>
  </div>
</Card>

<Modal
  bind:open={modalOpen}
  title="Nouvelle poche"
  description="Donne un nom à ta thématique et choisis les valeurs qui la composent."
>
  <div class="field">
    <label for="demo-name">Nom de la poche</label>
    <input id="demo-name" bind:value={pocketName} placeholder="ex. Transition énergétique" />
  </div>
  {#snippet footer()}
    <Button onclick={() => (modalOpen = false)}>Annuler</Button>
    <Button
      variant="primary"
      disabled={pocketName.trim() === ''}
      onclick={() => (modalOpen = false)}>Créer la poche</Button
    >
  {/snippet}
</Modal>

<style>
  .kpis {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 24px 56px;
  }
  .push {
    margin-left: auto;
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }
  .small {
    font-size: var(--text-sm);
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  label {
    font-size: var(--text-sm);
    font-weight: 600;
  }
  input {
    height: var(--touch-height);
    padding: 0 12px;
    border: 1px solid var(--color-border-input);
    border-radius: var(--radius-sm);
    font: inherit;
    color: var(--color-text);
  }
</style>
