// Choix d'affichage partagés par la Vue d'ensemble et les Poches (période, unité, tendance),
// et poche sélectionnée ; retrouvés à la réouverture (localStorage).
import type { Period } from './api'
import type { Unit } from './perf'

const KEY = 'overview-prefs'

interface Prefs {
  period: Period
  unit: Unit
  spark: 'day' | 'month'
  pocketId: number | null
}

const DEFAULTS: Prefs = { period: '1M', unit: 'pct', spark: 'day', pocketId: null }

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
  pocketId = $state<number | null>(this.#saved.pocketId)

  save() {
    localStorage.setItem(KEY, JSON.stringify({
        period: this.period,
        unit: this.unit,
        spark: this.spark,
        pocketId: this.pocketId,
      }))
  }
}

export const prefs = new OverviewPrefs()

// Enregistrement automatique à chaque changement (période, unité, tendance, poche)
$effect.root(() => {
  $effect(() => prefs.save())
})
