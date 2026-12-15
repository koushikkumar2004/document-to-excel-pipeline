import { useEffect, useState } from 'react'

// Tiny hash router: "#/" = landing site, "#/app/..." = dashboard workspace.
export type Route =
  | { page: 'landing' }
  | { page: 'app'; view: 'overview' | 'invoices' | 'failed' | 'upload'; invoiceId?: string }

export function parseHash(hash: string): Route {
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean)
  if (parts[0] !== 'app') return { page: 'landing' }
  const view = parts[1]
  if (view === 'invoices') return { page: 'app', view: 'invoices', invoiceId: parts[2] }
  if (view === 'failed') return { page: 'app', view: 'failed', invoiceId: parts[2] }
  if (view === 'upload') return { page: 'app', view: 'upload' }
  return { page: 'app', view: 'overview' }
}

export function navigate(path: string) {
  window.location.hash = path.startsWith('#') ? path : `#${path}`
}

export function useRoute() {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}

export function scrollToSection(id: string) {
  if (parseHash(window.location.hash).page !== 'landing') {
    navigate('/')
    setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' }), 80)
    return
  }
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' })
}
