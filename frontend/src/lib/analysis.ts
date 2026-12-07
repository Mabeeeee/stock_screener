// Analyse d'une action : fonctions pures de la barre latérale (testées dans analysis.test.ts).

/** Identifiant de valeur lu dans l'URL (`#/analyse/42`) ; null s'il est absent ou invalide. */
export function parseInstrumentId(param: string | null): number | null {
  if (param === null || !/^\d+$/.test(param)) return null
  const id = Number(param)
  return id > 0 && Number.isSafeInteger(id) ? id : null
}

/**
 * Déplacement au clavier dans une liste de `count` résultats : -1 = aucun choisi (le champ de
 * saisie). Les flèches bouclent : après le dernier, on revient au champ.
 */
export function moveActive(active: number, count: number, key: 'ArrowDown' | 'ArrowUp'): number {
  if (count === 0) return -1
  if (key === 'ArrowDown') return active >= count - 1 ? -1 : active + 1
  return active <= -1 ? count - 1 : active - 1
}
