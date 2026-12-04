// Routeur minimal basé sur le hash (#/poches…) : fonctionne tel quel dans pywebview
// comme sur un serveur web, sans configuration côté serveur.

export type RouteId = 'overview' | 'pockets' | 'analysis' | 'research' | 'components'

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
  // Catalogue des composants, pour le développement
  { id: 'components', path: '/composants', label: 'Composants', inNav: false },
]

function currentPath(): string {
  const hash = window.location.hash.replace(/^#/, '')
  return hash === '' ? '/' : hash
}

function resolve(path: string): Route {
  return routes.find((r) => r.path === path) ?? routes[0]
}

class Router {
  route = $state<Route>(resolve(currentPath()))

  constructor() {
    window.addEventListener('hashchange', () => {
      this.route = resolve(currentPath())
      window.scrollTo(0, 0)
    })
  }
}

export const router = new Router()

export function href(path: string): string {
  return `#${path}`
}
