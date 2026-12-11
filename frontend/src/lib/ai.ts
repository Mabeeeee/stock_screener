// Analyse IA : lecture du flux d'événements de l'API et rendu Markdown sûr (fonctions pures,
// testées). Voir docs/ia.md.

/** Événement du flux (une ligne JSON) renvoyé par la synthèse et la conversation. */
export type AiEvent =
  | { type: 'status'; text: string }
  | { type: 'thinking'; text: string }
  | { type: 'text'; text: string }
  | { type: 'done'; created_at?: string; model?: string }
  | { type: 'error'; message: string }

/**
 * Découpe un flux NDJSON reçu par morceaux quelconques (une ligne peut arriver en plusieurs
 * fois, ou plusieurs lignes d'un coup). `push` renvoie les objets complets reçus.
 */
export class NdjsonReader {
  #rest = ''

  push(chunk: string): unknown[] {
    this.#rest += chunk
    const lines = this.#rest.split('\n')
    this.#rest = lines.pop() ?? ''
    return lines.filter((l) => l.trim()).map((l) => JSON.parse(l))
  }

  /** Dernière ligne sans retour à la ligne final. */
  flush(): unknown[] {
    const last = this.#rest.trim()
    this.#rest = ''
    return last ? [JSON.parse(last)] : []
  }
}

/** Un message de la conversation, tel qu'affiché. */
export interface ChatTurn {
  role: 'user' | 'assistant'
  content: string
  /** Raisonnement du modèle (mode réflexion). */
  thinking?: string
  /** Réponse interrompue (bouton Arrêter) ou en erreur. */
  stopped?: boolean
  error?: string
}

/** Historique envoyé à l'API : échanges complets seulement (sans erreurs ni réponses vides). */
export function historyFor(turns: ChatTurn[]): { role: 'user' | 'assistant'; content: string }[] {
  const out: { role: 'user' | 'assistant'; content: string }[] = []
  for (let i = 0; i < turns.length; i++) {
    const t = turns[i]
    if (t.role === 'user') {
      const answer = turns[i + 1]
      const isLast = i === turns.length - 1
      if (isLast) out.push({ role: 'user', content: t.content })
      else if (answer?.role === 'assistant' && answer.content.trim() && !answer.error) {
        out.push({ role: 'user', content: t.content }, { role: 'assistant', content: answer.content })
      }
    }
  }
  return out
}

const ESCAPES: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}
const escapeHtml = (s: string) => s.replace(/[&<>"']/g, (c) => ESCAPES[c])

/** Gras et italique dans une ligne déjà échappée. */
function inline(s: string): string {
  return s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/(^|[^*])\*([^*\s][^*]*?)\*/g, '$1<em>$2</em>')
}

/**
 * Markdown minimal et sûr pour les réponses du modèle : titres (#, ##, ###), listes à puces
 * ou numérotées, gras, italique, paragraphes. Tout le HTML du texte est échappé.
 */
export function renderMarkdown(src: string): string {
  const out: string[] = []
  let list: 'ul' | 'ol' | null = null
  let paragraph: string[] = []

  const closeParagraph = () => {
    if (paragraph.length) out.push(`<p>${paragraph.join('<br>')}</p>`)
    paragraph = []
  }
  const closeList = () => {
    if (list) out.push(`</${list}>`)
    list = null
  }

  for (const raw of src.replace(/\r\n/g, '\n').split('\n')) {
    const line = raw.trimEnd()
    const heading = /^(#{1,4})\s+(.*)$/.exec(line)
    const bullet = /^\s*[-*•]\s+(.*)$/.exec(line)
    const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line)
    if (!line.trim()) {
      closeParagraph()
      closeList()
    } else if (heading) {
      closeParagraph()
      closeList()
      out.push(`<h4>${inline(escapeHtml(heading[2]))}</h4>`)
    } else if (bullet || numbered) {
      closeParagraph()
      const kind = bullet ? 'ul' : 'ol'
      if (list !== kind) {
        closeList()
        out.push(`<${kind}>`)
        list = kind
      }
      out.push(`<li>${inline(escapeHtml((bullet ?? numbered)![1]))}</li>`)
    } else {
      closeList()
      paragraph.push(inline(escapeHtml(line.trim())))
    }
  }
  closeParagraph()
  closeList()
  return out.join('')
}

/** Questions proposées pour lancer la conversation. */
export const SUGGESTIONS = [
  'Le prix actuel est-il cohérent avec le free cash-flow ?',
  'Que retenir des dernières publications de résultats ?',
  'Quels sont les principaux risques ?',
  'La valorisation est-elle élevée par rapport à son historique ?',
]
