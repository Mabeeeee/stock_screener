<script lang="ts">
  // Panneau « Analyse IA » de la Recherche avancée : synthèse de la valeur, puis conversation
  // avec le modèle sur le même dossier. Avertissement permanent : opinion, pas un conseil.
  // Voir docs/ia.md.
  import { tick } from 'svelte'
  import { historyFor, renderMarkdown, SUGGESTIONS, type AiEvent, type ChatTurn } from '../ai'
  import { api, type AiState } from '../api'
  import { formatDateTime } from '../format'
  import Button from './Button.svelte'
  import Modal from './Modal.svelte'

  interface Props {
    instrumentId: number
    name: string
    onclose: () => void
  }

  let { instrumentId, name, onclose }: Props = $props()

  let info = $state<AiState | null>(null)
  let stateError = $state<string | null>(null)
  /** Synthèse affichée (en cours de génération ou enregistrée). */
  let summary = $state<ChatTurn | null>(null)
  let summaryMeta = $state<{ created_at: string; model: string; stale: boolean } | null>(null)
  let turns = $state<ChatTurn[]>([])
  let question = $state('')
  /** Génération en cours : synthèse ou réponse. */
  let busy = $state<'summary' | 'chat' | null>(null)
  let status = $state<string | null>(null)
  let controller: AbortController | null = null
  let scroller = $state<HTMLElement | null>(null)

  let dossierOpen = $state(false)
  let dossier = $state<string | null>(null)

  $effect(() => {
    const current = instrumentId
    controller?.abort()
    info = null
    stateError = null
    summary = null
    summaryMeta = null
    turns = []
    busy = null
    status = null
    dossier = null
    api
      .aiState(current)
      .then((s) => {
        if (instrumentId !== current) return
        info = s
        if (s.summary) {
          summary = { role: 'assistant', content: s.summary.content }
          summaryMeta = { created_at: s.summary.created_at, model: s.summary.model, stale: s.summary.stale }
        }
      })
      .catch((e: Error) => {
        if (instrumentId === current) stateError = e.message
      })
    return () => controller?.abort()
  })

  const ready = $derived(info?.model_ready ?? false)

  async function scrollDown() {
    await tick()
    scroller?.scrollTo({ top: scroller.scrollHeight, behavior: 'smooth' })
  }

  /** Applique un événement du flux au message en cours. */
  function apply(turn: ChatTurn, event: AiEvent) {
    if (event.type === 'status') status = event.text
    else if (event.type === 'thinking') {
      status = 'Réflexion…'
      turn.thinking = (turn.thinking ?? '') + event.text
    } else if (event.type === 'text') {
      status = 'Rédaction…'
      turn.content += event.text
    } else if (event.type === 'error') turn.error = event.message
  }

  async function run(turn: ChatTurn, call: (signal: AbortSignal, onEvent: (e: AiEvent) => void) => Promise<void>) {
    controller = new AbortController()
    const current = instrumentId
    try {
      await call(controller.signal, (event) => {
        if (instrumentId !== current) return
        apply(turn, event)
        if (event.type === 'text') scrollDown()
      })
    } catch (e) {
      if ((e as Error).name === 'AbortError') turn.stopped = true
      else turn.error = (e as Error).message
    } finally {
      if (instrumentId === current) {
        busy = null
        status = null
      }
    }
  }

  async function generateSummary() {
    if (busy) return
    busy = 'summary'
    summary = { role: 'assistant', content: '' }
    summaryMeta = null
    const turn = summary
    let created: { created_at?: string; model?: string } = {}
    await run(turn, (signal, onEvent) =>
      api.aiSummary(instrumentId, (e) => {
        if (e.type === 'done') created = e
        onEvent(e)
      }, signal),
    )
    if (created.created_at && !turn.error && !turn.stopped) {
      summaryMeta = { created_at: created.created_at, model: created.model ?? info?.model ?? '', stale: false }
    }
  }

  async function ask(text: string) {
    const q = text.trim()
    if (!q || busy) return
    question = ''
    turns.push({ role: 'user', content: q })
    const history = historyFor(turns)
    turns.push({ role: 'assistant', content: '' })
    const turn = turns[turns.length - 1]
    busy = 'chat'
    scrollDown()
    await run(turn, (signal, onEvent) => api.aiChat(instrumentId, history, onEvent, signal))
  }

  function stop() {
    controller?.abort()
  }

  async function showDossier() {
    dossierOpen = true
    if (dossier === null) {
      try {
        dossier = await api.aiDossier(instrumentId)
      } catch (e) {
        dossier = `Dossier indisponible : ${(e as Error).message}`
      }
    }
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault()
      ask(question)
    }
  }
</script>

{#snippet answer(turn: ChatTurn, live: boolean)}
  {#if turn.thinking}
    <details class="thinking">
      <summary>{live && !turn.content ? 'Réflexion en cours…' : 'Raisonnement du modèle'}</summary>
      <p>{turn.thinking}</p>
    </details>
  {/if}
  {#if turn.content}
    <div class="md">{@html renderMarkdown(turn.content)}</div>
  {:else if live}
    <p class="muted small">{status ?? 'Préparation…'}</p>
  {/if}
  {#if turn.stopped}<p class="muted small">Réponse interrompue.</p>{/if}
  {#if turn.error}<p class="error small" role="alert">{turn.error}</p>{/if}
{/snippet}

<aside class="panel" aria-label="Analyse IA de {name}">
  <header class="head">
    <div>
      <h2>Analyse IA</h2>
      <p class="muted small">{info ? `${info.model} · local` : 'Modèle de langage'}</p>
    </div>
    <button type="button" class="close" onclick={onclose} aria-label="Fermer l'analyse IA">×</button>
  </header>

  <p class="disclaimer" role="note">
    Opinion générée par un modèle de langage à partir des données de l'application. Ce n'est
    <strong>pas un conseil en investissement</strong>. Le modèle peut se tromper : vérifie les
    chiffres dans les tableaux.
  </p>

  <div class="scroll" bind:this={scroller}>
    {#if stateError}
      <p class="error small">Analyse IA indisponible : {stateError}</p>
    {:else if !info}
      <p class="muted small">Connexion au modèle…</p>
    {:else if !ready}
      <div class="notice-box">
        <p><strong>Modèle non disponible.</strong></p>
        <p class="small">{info.detail}</p>
      </div>
    {/if}

    {#if info}
      <section class="summary">
        <div class="row">
          <h3>Synthèse</h3>
          {#if busy === 'summary'}
            <Button onclick={stop}>Arrêter</Button>
          {:else if ready}
            <Button variant={summary ? 'secondary' : 'primary'} onclick={generateSummary} disabled={busy !== null}>
              {summary ? 'Régénérer' : 'Générer la synthèse'}
            </Button>
          {/if}
        </div>
        {#if summaryMeta}
          <p class="muted small">
            Générée le {formatDateTime(summaryMeta.created_at)} par {summaryMeta.model}.
            {#if summaryMeta.stale}<span class="warn">Comptes ou annonces modifiés depuis : régénère-la.</span>{/if}
          </p>
        {/if}
        {#if summary}
          {@render answer(summary, busy === 'summary')}
        {:else if ready}
          <p class="muted small">
            Faits marquants, santé financière, valorisation et points de vigilance, à partir des
            comptes, des cours, des annonces et des publications de résultats. Environ 2 minutes
            avec le modèle local.
          </p>
        {/if}
      </section>

      {#if ready}
        <section class="chat" aria-label="Conversation">
          <h3>Questions</h3>
          {#each turns as turn, i (i)}
            {#if turn.role === 'user'}
              <p class="user">{turn.content}</p>
            {:else}
              <div class="assistant">{@render answer(turn, busy === 'chat' && i === turns.length - 1)}</div>
            {/if}
          {/each}
          {#if turns.length === 0}
            <ul class="suggestions">
              {#each SUGGESTIONS as s (s)}
                <li><button type="button" class="suggestion" disabled={busy !== null} onclick={() => ask(s)}>{s}</button></li>
              {/each}
            </ul>
          {/if}
        </section>
      {/if}
    {/if}
  </div>

  {#if ready}
    <form
      class="ask"
      onsubmit={(e) => {
        e.preventDefault()
        ask(question)
      }}
    >
      <label class="visually-hidden" for="ai-question">Question sur {name}</label>
      <textarea
        id="ai-question"
        class="input"
        rows="2"
        placeholder="Pose une question sur {name}…"
        bind:value={question}
        onkeydown={onKey}
        disabled={busy === 'summary'}
      ></textarea>
      {#if busy === 'chat'}
        <Button onclick={stop}>Arrêter</Button>
      {:else}
        <Button type="submit" variant="primary" disabled={!question.trim() || busy !== null}>Envoyer</Button>
      {/if}
    </form>
  {/if}

  <footer class="foot">
    <button type="button" class="link small" onclick={showDossier}>Données envoyées au modèle</button>
  </footer>
</aside>

<Modal bind:open={dossierOpen} title="Données envoyées au modèle" description="Le dossier de {name}, construit par l'application à chaque question.">
  <pre class="dossier">{dossier ?? 'Préparation du dossier…'}</pre>
</Modal>

<style>
  .panel {
    position: sticky;
    top: 16px;
    height: calc(100vh - 32px);
    display: flex;
    flex-direction: column;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-card);
    overflow: hidden;
  }
  .head {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    padding: 18px 20px 8px;
  }
  h2 {
    font-size: 18px;
    font-weight: 600;
  }
  h3 {
    font-size: var(--text-base);
    font-weight: 600;
  }
  .close {
    border: 0;
    background: none;
    font-size: 22px;
    line-height: 1;
    cursor: pointer;
    color: var(--color-text-muted);
    padding: 4px 8px;
  }
  .disclaimer {
    margin: 0 20px 8px;
    padding: 8px 12px;
    border-radius: var(--radius-sm);
    background: var(--color-accent-soft);
    font-size: var(--text-xs);
    color: var(--color-text-secondary);
  }
  .scroll {
    flex: 1;
    overflow-y: auto;
    padding: 8px 20px 16px;
    display: flex;
    flex-direction: column;
    gap: 20px;
  }
  .row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 4px;
  }
  .small {
    font-size: var(--text-sm);
  }
  .error {
    color: var(--color-down);
  }
  .warn {
    color: var(--color-down);
  }
  .notice-box {
    padding: 12px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .thinking {
    margin: 8px 0;
    font-size: var(--text-xs);
    color: var(--color-text-muted);
  }
  .thinking summary {
    cursor: pointer;
  }
  .thinking p {
    white-space: pre-wrap;
    max-height: 200px;
    overflow-y: auto;
    margin-top: 4px;
  }
  .md {
    font-size: var(--text-base);
    line-height: 1.55;
  }
  .md :global(h4) {
    font-size: var(--text-base);
    font-weight: 600;
    margin: 14px 0 4px;
  }
  .md :global(p) {
    margin: 6px 0;
  }
  .md :global(ul),
  .md :global(ol) {
    margin: 6px 0;
    padding-left: 20px;
  }
  .chat {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .user {
    align-self: flex-end;
    max-width: 85%;
    padding: 8px 12px;
    border-radius: var(--radius-md);
    background: var(--color-chip-bg);
    white-space: pre-wrap;
  }
  .suggestions {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .suggestion {
    width: 100%;
    text-align: left;
    padding: 8px 12px;
    border: 1px solid var(--color-border-control);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
    color: var(--color-text-secondary);
    font: inherit;
    font-size: var(--text-sm);
    cursor: pointer;
  }
  .suggestion:hover:not(:disabled) {
    border-color: var(--color-accent);
    color: var(--color-accent-text);
  }
  .ask {
    display: flex;
    gap: 8px;
    align-items: flex-end;
    padding: 12px 20px;
    border-top: 1px solid var(--color-border);
  }
  .ask textarea {
    flex: 1;
    resize: none;
    height: auto;
    padding: 8px 10px;
    font: inherit;
  }
  .foot {
    padding: 0 20px 12px;
  }
  .dossier {
    white-space: pre-wrap;
    font-size: var(--text-xs);
    max-height: 60vh;
    overflow-y: auto;
    max-width: 760px;
  }
</style>
