// État du serveur et des cours, partagé : l'en-tête l'affiche, la Vue d'ensemble se recharge
// quand `quotes_as_of` change (nouveaux cours toutes les 5 min pendant la séance).
import { api, type Status } from './api'

const POLL_MS = 60_000
const POLL_REFRESHING_MS = 3_000

class StatusStore {
  status = $state<Status | null>(null)
  offline = $state(false)
  /** Clic sur « actualiser » en attente de la réponse du serveur. */
  requested = $state(false)

  readonly refreshing = $derived(this.requested || (this.status?.prices_refreshing ?? false))

  private timer: ReturnType<typeof setTimeout> | undefined
  private users = 0

  /** À appeler au montage ; renvoie la fonction d'arrêt. */
  start(): () => void {
    if (this.users++ === 0) this.poll()
    return () => {
      if (--this.users === 0) clearTimeout(this.timer)
    }
  }

  async poll() {
    clearTimeout(this.timer)
    try {
      this.status = await api.status()
      this.offline = false
    } catch {
      this.offline = true
    }
    if (this.users > 0) {
      this.timer = setTimeout(
        () => this.poll(),
        this.status?.prices_refreshing ? POLL_REFRESHING_MS : POLL_MS,
      )
    }
  }

  async refresh() {
    this.requested = true
    try {
      await api.refreshPrices()
    } catch {
      // serveur injoignable : poll() l'affichera
    } finally {
      this.requested = false
    }
    await this.poll()
  }
}

export const serverStatus = new StatusStore()
