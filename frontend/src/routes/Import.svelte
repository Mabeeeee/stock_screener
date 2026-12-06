<script lang="ts">
  // Import des avis PDF Fortuneo : dépôt → aperçu ligne par ligne → validation.
  // Les PDF sont lus par l'API locale, en mémoire : ils ne sont ni copiés ni envoyés ailleurs.
  import {
    api,
    type Decision,
    type ImportLine,
    type ImportPreview,
    type ImportResult,
    type LineStatus,
    type SearchHit,
    type ValueChoice,
  } from '../lib/api'
  import Button from '../lib/components/Button.svelte'
  import Card from '../lib/components/Card.svelte'
  import ValuePicker from '../lib/components/ValuePicker.svelte'
  import { formatDate, formatDateTime, frDecimal } from '../lib/format'
  import { href } from '../lib/router.svelte'

  const STATUS: Record<LineStatus, string> = {
    NEW: 'Nouvelle',
    DUPLICATE: 'Déjà importée',
    UNKNOWN_VALUE: 'Valeur inconnue',
    CHECK: 'À vérifier',
    INVALID: 'Illisible',
  }
  const KIND = { BUY: 'Achat', SELL: 'Vente', TTF: 'TTF', '?': '?' }

  let preview = $state<ImportPreview | null>(null)
  let result = $state<ImportResult | null>(null)
  let included = $state<Record<string, boolean>>({})
  /** Valeur choisie à la main, par ISIN (vaut pour toutes les lignes de cet ISIN). */
  let chosen = $state<Record<string, SearchHit>>({})
  let busy = $state<string | null>(null)
  let error = $state<string | null>(null)
  let dragging = $state(false)
  let ignored = $state(0)

  let fileInput = $state<HTMLInputElement>()
  let folderInput = $state<HTMLInputElement>()

  const counts = $derived.by(() => {
    const c: Partial<Record<LineStatus, number>> = {}
    for (const line of preview?.lines ?? []) c[line.status] = (c[line.status] ?? 0) + 1
    return c
  })
  const selected = $derived(
    (preview?.lines ?? []).filter((line) => included[line.id] && importable(line)).length,
  )

  function importable(line: ImportLine): boolean {
    if (line.status === 'UNKNOWN_VALUE') return line.isin in chosen
    return line.status === 'NEW' || line.status === 'CHECK'
  }

  function toBase64(buffer: ArrayBuffer): string {
    const bytes = new Uint8Array(buffer)
    let binary = ''
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
    }
    return btoa(binary)
  }

  async function load(files: File[], fromFolder = false) {
    const pdfs = files.filter((f) =>
      fromFolder ? /^ereleve.*\.pdf$/i.test(f.name) : /\.pdf$/i.test(f.name),
    )
    ignored = files.length - pdfs.length
    if (!pdfs.length) {
      error = fromFolder ? 'Aucun fichier Ereleve*.pdf dans ce dossier' : 'Aucun fichier PDF'
      return
    }
    busy = `Lecture de ${pdfs.length} avis…`
    error = null
    result = null
    try {
      const payload = await Promise.all(
        pdfs.map(async (f) => ({ name: f.name, content_base64: toBase64(await f.arrayBuffer()) })),
      )
      preview = await api.importPreview(payload)
      chosen = {}
      included = Object.fromEntries(preview.lines.map((l) => [l.id, l.status === 'NEW']))
    } catch (e) {
      error = (e as Error).message
    } finally {
      busy = null
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    dragging = false
    load([...(event.dataTransfer?.files ?? [])])
  }

  function choose(line: ImportLine, hit: SearchHit) {
    chosen[line.isin] = hit
    for (const other of preview?.lines ?? []) {
      if (other.isin === line.isin && importable(other) && other.status !== 'CHECK') {
        included[other.id] = true
      }
    }
  }

  async function chooseCandidate(line: ImportLine, index: number) {
    const c: ValueChoice = line.candidates[index]
    busy = 'Ajout de la valeur…'
    try {
      const hit = c.instrument_id
        ? { instrument_id: c.instrument_id, name: c.name, ticker: c.ticker, market: c.market } as SearchHit
        : await api.addFromOnline({ candidate: c.candidate!, isin: line.isin, instrument_id: null })
      choose(line, hit)
    } catch (e) {
      error = (e as Error).message
    } finally {
      busy = null
    }
  }

  async function commit() {
    if (!preview) return
    const decisions: Record<string, Decision> = {}
    for (const line of preview.lines) {
      const take = included[line.id] && importable(line)
      decisions[line.id] = {
        include: take,
        force: take && line.status === 'CHECK',
        instrument_id: chosen[line.isin]?.instrument_id ?? null,
      }
    }
    busy = 'Import…'
    error = null
    try {
      result = await api.importCommit(preview.id, decisions)
    } catch (e) {
      error = (e as Error).message
    } finally {
      busy = null
    }
  }

  function restart() {
    preview = null
    result = null
    error = null
  }

  function valueLabel(line: ImportLine): string {
    const v = chosen[line.isin] ?? line.value
    return v ? `${v.name} · ${v.ticker ?? '—'}` : ''
  }

  const lineById = $derived(Object.fromEntries((preview?.lines ?? []).map((l) => [l.id, l])))
</script>

<Card title="Importer des avis Fortuneo">
  {#snippet actions()}
    <a href={href('/')}>← Vue d'ensemble</a>
  {/snippet}

  {#if !preview}
    <div
      class="drop"
      class:dragging
      role="region"
      aria-label="Dépôt des avis"
      ondragover={(e) => {
        e.preventDefault()
        dragging = true
      }}
      ondragleave={() => (dragging = false)}
      ondrop={onDrop}
    >
      <p class="strong">Dépose ici tes avis d'opéré et tes avis de TTF (PDF)</p>
      <p class="muted">
        Plusieurs fichiers à la fois. Ils sont lus sur ton ordinateur et ne sont pas conservés.
      </p>
      <div class="buttons">
        <Button onclick={() => fileInput?.click()}>Choisir des fichiers</Button>
        <Button onclick={() => folderInput?.click()}>Importer un dossier</Button>
      </div>
      <input
        bind:this={fileInput}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        hidden
        onchange={(e) => load([...(e.currentTarget.files ?? [])])}
      />
      <input
        bind:this={folderInput}
        type="file"
        hidden
        {...{ webkitdirectory: true }}
        onchange={(e) => load([...(e.currentTarget.files ?? [])], true)}
      />
    </div>
  {/if}

  {#if busy}<p class="notice" role="status">{busy}</p>{/if}
  {#if error}<p class="notice error" role="alert">{error}</p>{/if}

  {#if preview && !result}
    <div class="summary">
      <p>
        <strong>{preview.files.length} avis</strong>, {preview.lines.length} lignes :
        {#each Object.entries(counts) as [status, n], i (status)}
          {i ? ' · ' : ''}<span class="status s-{status}">{n} {STATUS[status as LineStatus].toLowerCase()}</span>
        {/each}
        {#if ignored}<span class="muted"> · {ignored} fichier(s) ignoré(s)</span>{/if}
      </p>
      {#each preview.new_accounts as a (a.number)}
        <p class="notice">Nouveau compte {a.kind} n° {a.number} : il sera créé à l'import.</p>
      {/each}
      {#each preview.files.filter((f) => f.problems.length) as f (f.name)}
        <p class="notice error">{f.name} : {f.problems.join(' ; ')}</p>
      {/each}
    </div>

    <div class="data-table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th scope="col">Importer</th>
            <th scope="col">Statut</th>
            <th scope="col">Date</th>
            <th scope="col">Opération</th>
            <th scope="col">Valeur</th>
            <th scope="col">Quantité</th>
            <th scope="col">Cours</th>
            <th scope="col">Frais</th>
            <th scope="col">Net / TTF</th>
          </tr>
        </thead>
        <tbody>
          {#each preview.lines as line (line.id)}
            <tr class:dim={!importable(line)}>
              <td>
                {#if importable(line)}
                  <label class="check">
                    <input type="checkbox" bind:checked={included[line.id]} />
                    {#if line.status === 'CHECK'}<span>quand même</span>{/if}
                  </label>
                {:else}
                  <span class="muted">—</span>
                {/if}
              </td>
              <td><span class="status s-{line.status}">{STATUS[line.status]}</span></td>
              <td>{line.executed_at ? formatDateTime(line.executed_at) : formatDate(line.trade_date)}</td>
              <td>{KIND[line.kind]}</td>
              <td class="value">
                <span class="strong">{line.name}</span>
                <span class="muted small">{line.isin}{line.venue ? ` · ${line.venue}` : ''}</span>
                {#if line.status === 'UNKNOWN_VALUE' && !(line.isin in chosen)}
                  <ValuePicker value={null} label="Choisir la valeur" initialQuery={line.name} onpick={(hit) => choose(line, hit)} />
                {:else if valueLabel(line)}
                  <span class="small">→ {valueLabel(line)}</span>
                  {#if line.candidates.length > 1 && line.status !== 'DUPLICATE'}
                    <select
                      class="input small-select"
                      aria-label="Autre cotation"
                      onchange={(e) => chooseCandidate(line, Number(e.currentTarget.value))}
                    >
                      <option value="" selected disabled>Autre cotation…</option>
                      {#each line.candidates as c, i (c.ticker)}
                        <option value={i}>{c.ticker} · {c.market}</option>
                      {/each}
                    </select>
                  {/if}
                {/if}
                {#each line.problems as p (p)}<span class="small tone-down">{p}</span>{/each}
                {#each line.warnings as w (w)}<span class="small muted">{w}</span>{/each}
              </td>
              <td>{frDecimal(line.quantity)}</td>
              <td>
                {#if line.kind === 'TTF'}
                  {frDecimal(line.ttf_rate ? String(Number(line.ttf_rate) * 100) : null, 2)} %
                {:else}
                  {frDecimal(line.price)} {line.currency === 'EUR' ? '€' : line.currency}
                {/if}
              </td>
              <td>{line.kind === 'TTF' ? '' : `${frDecimal(line.fees_eur, 2)} €`}</td>
              <td class="strong">
                {frDecimal(line.kind === 'TTF' ? line.ttf_amount_eur : line.net_eur, 2)} €
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>

    <div class="footer">
      <Button onclick={restart}>Annuler</Button>
      <Button variant="primary" disabled={!selected || !!busy} onclick={commit}>
        Importer {selected} ligne{selected > 1 ? 's' : ''}
      </Button>
    </div>
  {/if}

  {#if result}
    <div class="notice ok" role="status">
      {result.trades} transaction{result.trades > 1 ? 's' : ''} et {result.ttfs} TTF importée{result.ttfs > 1 ? 's' : ''}.
      {#if result.accounts_created.length}Compte créé : {result.accounts_created.join(', ')}.{/if}
      {#if result.instruments_added.length}Valeurs ajoutées : {result.instruments_added.join(', ')}.{/if}
      Les cours des nouvelles valeurs arrivent dans la minute.
    </div>
    <ul class="messages">
      {#each result.lines.filter((r) => r.outcome !== 'IMPORTED' || r.messages.some((m) => m.startsWith('Vente'))) as r (r.id)}
        <li>
          <span class="status s-{r.outcome === 'IMPORTED' ? 'NEW' : r.outcome === 'ERROR' ? 'INVALID' : 'DUPLICATE'}">
            {r.outcome === 'IMPORTED' ? 'Importée' : r.outcome === 'ERROR' ? 'Erreur' : 'Non importée'}
          </span>
          {lineById[r.id]?.name} ({formatDate(lineById[r.id]?.trade_date ?? '')}) :
          {r.messages.filter((m) => !m.startsWith('Valeur ajoutée')).join(' ; ')}
        </li>
      {/each}
    </ul>
    <div class="footer">
      <a href={href('/')}>Voir le journal</a>
      <Button variant="primary" onclick={restart}>Importer d'autres avis</Button>
    </div>
  {/if}
</Card>

<style>
  .drop {
    border: 2px dashed var(--color-border-control);
    border-radius: var(--radius-lg);
    padding: 40px 24px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    text-align: center;
  }
  .drop.dragging {
    border-color: var(--color-accent);
    background: var(--color-accent-soft);
  }
  .strong {
    font-weight: 600;
  }
  .buttons {
    display: flex;
    gap: 10px;
    margin-top: 8px;
  }
  .summary {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin: 8px 0 16px;
  }
  .status {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: var(--text-xs);
    font-weight: 600;
    white-space: nowrap;
    background: var(--color-chip-bg);
    color: var(--color-text-secondary);
  }
  .s-NEW {
    background: #e7f5ee;
    color: var(--color-up);
  }
  .s-CHECK,
  .s-UNKNOWN_VALUE,
  .s-INVALID {
    background: #fdf0e7;
    color: var(--color-down);
  }
  .value {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 280px;
  }
  .small {
    font-size: var(--text-xs);
  }
  .small-select {
    height: 30px;
    font-size: var(--text-xs);
    max-width: 240px;
  }
  .check {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: var(--text-xs);
  }
  .dim td {
    color: var(--color-text-muted);
  }
  .footer {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    gap: 12px;
    margin-top: 16px;
  }
  .messages {
    margin: 12px 0 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: var(--text-sm);
  }
</style>
