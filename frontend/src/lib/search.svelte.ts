// Recherche d'une valeur, partagée par la saisie manuelle (ValuePicker) et la barre latérale
// de l'Analyse : référentiel local à la frappe (sans accents, nom / ticker / ISIN), puis Yahoo
// à la demande (une valeur absente du référentiel y est ajoutée quand on la choisit).
import { api, type OnlineHit, type SearchHit } from './api'

const DEBOUNCE_MS = 200
export const MIN_QUERY = 2

export class InstrumentSearch {
  query = $state('')
  hits = $state<SearchHit[]>([])
  /** null : recherche en ligne pas encore lancée pour cette saisie. */
  online = $state<OnlineHit[] | null>(null)
  busy = $state(false)
  error = $state<string | null>(null)

  readonly trimmed = $derived(this.query.trim())
  readonly active = $derived(this.trimmed.length >= MIN_QUERY)

  #timer: ReturnType<typeof setTimeout> | undefined
  #seq = 0

  constructor(initial = '') {
    this.query = initial
  }

  /** À appeler à chaque frappe. */
  input() {
    this.online = null
    this.error = null
    clearTimeout(this.#timer)
    if (!this.active) {
      this.hits = []
      return
    }
    const q = this.trimmed
    const seq = ++this.#seq
    this.#timer = setTimeout(async () => {
      try {
        const hits = await api.searchInstruments(q)
        if (seq === this.#seq) this.hits = hits // une réponse lente n'écrase pas la suivante
      } catch (e) {
        this.error = (e as Error).message
      }
    }, DEBOUNCE_MS)
  }

  async searchOnline() {
    this.busy = true
    this.error = null
    try {
      this.online = await api.searchOnline(this.trimmed)
    } catch (e) {
      this.error = (e as Error).message
    } finally {
      this.busy = false
    }
  }

  /** Ajoute au référentiel une valeur trouvée en ligne ; null en cas d'échec. */
  async addOnline(hit: OnlineHit): Promise<SearchHit | null> {
    this.busy = true
    this.error = null
    try {
      return await api.addFromOnline(hit)
    } catch (e) {
      this.error = (e as Error).message
      return null
    } finally {
      this.busy = false
    }
  }

  clear() {
    clearTimeout(this.#timer)
    this.#seq++
    this.query = ''
    this.hits = []
    this.online = null
    this.error = null
  }
}
