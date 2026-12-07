// Choix d'affichage du graphique de l'Analyse (période, moyennes mobiles visibles), communs à
// toutes les valeurs et retrouvés à la réouverture (localStorage).
import type { MaLength, Period } from './api'

const KEY = 'analysis-prefs'

export const MA_LENGTHS: MaLength[] = [10, 50, 100, 200]

/** Couleurs des moyennes mobiles : validées (daltonisme, contraste sur fond blanc), distinctes
 * du vert et de l'orange des chandeliers. Voir docs/analyse.md. */
export const MA_COLORS: Record<MaLength, string> = {
  10: '#e24d8b',
  50: '#2457f5',
  100: '#00a0b8',
  200: '#6a4ce2',
}

interface Saved {
  period: Period
  averages: Record<MaLength, boolean>
}

const DEFAULTS: Saved = {
  period: '6M',
  averages: { 10: true, 50: true, 100: true, 200: true },
}

function load(): Saved {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? '{}')
    return { ...DEFAULTS, ...saved, averages: { ...DEFAULTS.averages, ...saved.averages } }
  } catch {
    return DEFAULTS
  }
}

class AnalysisPrefs {
  #saved = load()
  period = $state<Period>(this.#saved.period)
  averages = $state<Record<MaLength, boolean>>(this.#saved.averages)

  save() {
    localStorage.setItem(KEY, JSON.stringify({ period: this.period, averages: this.averages }))
  }
}

export const analysisPrefs = new AnalysisPrefs()
