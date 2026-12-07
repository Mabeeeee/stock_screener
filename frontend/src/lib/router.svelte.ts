// Routeur minimal basé sur le hash (#/poches…) : fonctionne tel quel dans pywebview
// comme sur un serveur web, sans configuration côté serveur.

export type RouteId = 'overview' | 'pockets' | 'analysis' | 'research' | 'import' | 'components'

export interface Route {
  id: RouteId
  path: string
  label: string
  inNav: boolean
}

export const routes: Route[] = [
  { id: 'overview', path: '/', label: "Vue d'ensemble", inNav: true },
  { id: 'pockets', path: '/poches', label: 'Poches', inNav: true },
  { id: 'analysis', path: '/analyse', label: 'Analyse', inNav: true },
  { id: 'research', path: '/recherche', label: 'Recherche avancée', inNav: true },
  { id: 'import', path: '/import', label: 'Import des avis', inNav: false },
  // Catalogue des composants, pour le développement
  { id: 'components', path: '/composants', label: 'Composants', inNav: false },
]

function currentPath(): string {
  const hash = window.location.hash.replace(/^#/, '')
  return hash === '' ? '/' : hash
}

/** Route et paramètre éventuel : `/analyse/42` → Analyse, « 42 ». */
export function resolve(path: string): { route: Route; param: string | null } {
  for (const route of routes) {
    if (path === route.path) return { route, param: null }
    if (route.path !== '/' && path.startsWith(`${route.path}/`)) {
      return { route, param: decodeURIComponent(path.slice(route.path.length + 1)) || null }
    }
  }
  return { route: routes[0], param: null }
}

class Router {
  #initial = resolve(currentPath())
  route = $state<Route>(this.#initial.route)
  /** Paramètre de la route : valeur ouverte dans l'Analyse… */
  param = $state<string | null>(this.#initial.param)

  constructor() {
    window.addEventListener('hashchange', () => {
      const { route, param } = resolve(currentPath())
      // Changer de valeur dans l'Analyse ne remonte pas en haut de la page
      if (route.id !== this.route.id) window.scrollTo(0, 0)
      this.route = route
      this.param = param
    })
  }
}

export const router = new Router()

export function href(path: string): string {
  return `#${path}`
}

/** Fiche d'une valeur dans l'Analyse. */
export function analysisHref(instrumentId: number): string {
  return href(`/analyse/${instrumentId}`)
}
