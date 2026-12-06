// Choix d'affichage de la Vue d'ensemble, retrouvés à la réouverture (localStorage).
import type { Period } from './api'
import type { Unit } from './perf'

const KEY = 'overview-prefs'

interface Prefs {
  period: Period
  unit: Unit
  spark: 'day' | 'month'
}

const DEFAULTS: Prefs = { period: '1M', unit: 'pct', spark: 'day' }

function load(): Prefs {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') }
  } catch {
    return DEFAULTS
  }
}

class OverviewPrefs {
  #saved = load()
  period = $state<Period>(this.#saved.period)
  unit = $state<Unit>(this.#saved.unit)
  spark = $state<'day' | 'month'>(this.#saved.spark)

  save() {
    localStorage.setItem(KEY, JSON.stringify({ period: this.period, unit: this.unit, spark: this.spark }))
  }
}

export const prefs = new OverviewPrefs()
