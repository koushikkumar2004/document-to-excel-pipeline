import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, ConnectionError, type Health, type InvoiceSummary, type Stats } from './api'

interface StoreValue {
  invoices: InvoiceSummary[]
  stats: Stats | null
  health: Health | null
  loading: boolean
  /** null = connected; string = why the API could not be reached */
  connectionError: string | null
  lastUpdated: Date | null
  refresh: () => Promise<void>
  uploadFiles: (files: File[]) => Promise<{ created: InvoiceSummary[]; errors: { name: string; message: string }[] }>
  retry: (id: string) => Promise<void>
  remove: (id: string) => Promise<void>
}

const StoreContext = createContext<StoreValue | null>(null)

export function InvoiceStoreProvider({ children }: { children: ReactNode }) {
  const [invoices, setInvoices] = useState<InvoiceSummary[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [loading, setLoading] = useState(true)
  const [connectionError, setConnectionError] = useState<string | null>(null)
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null)
  const inFlight = useRef(false)

  const refresh = useCallback(async () => {
    if (inFlight.current) return
    inFlight.current = true
    try {
      const [list, s] = await Promise.all([api.list(), api.stats()])
      setInvoices(list)
      setStats(s)
      setConnectionError(null)
      setLastUpdated(new Date())
    } catch (err) {
      setConnectionError(err instanceof ConnectionError ? err.message : (err as Error).message)
    } finally {
      inFlight.current = false
      setLoading(false)
    }
  }, [])

  const refreshHealth = useCallback(async () => {
    try {
      setHealth(await api.health())
    } catch {
      setHealth(null)
    }
  }, [])

  useEffect(() => {
    refresh()
    refreshHealth()
  }, [refresh, refreshHealth])

  // Poll quickly while something is queued/processing, slowly otherwise.
  const active = invoices.some((i) => i.status === 'queued' || i.status === 'processing')
  useEffect(() => {
    const id = window.setInterval(refresh, active ? 2500 : 15000)
    return () => window.clearInterval(id)
  }, [active, refresh])
  useEffect(() => {
    const id = window.setInterval(refreshHealth, 20000)
    return () => window.clearInterval(id)
  }, [refreshHealth])

  const uploadFiles = useCallback(
    async (files: File[]) => {
      const created: InvoiceSummary[] = []
      const errors: { name: string; message: string }[] = []
      for (const file of files) {
        try {
          created.push(await api.upload(file))
        } catch (err) {
          errors.push({ name: file.name, message: (err as Error).message })
        }
      }
      await refresh()
      return { created, errors }
    },
    [refresh],
  )

  const retry = useCallback(
    async (id: string) => {
      await api.retry(id)
      await refresh()
    },
    [refresh],
  )

  const remove = useCallback(
    async (id: string) => {
      await api.remove(id)
      await refresh()
    },
    [refresh],
  )

  const value = useMemo(
    () => ({ invoices, stats, health, loading, connectionError, lastUpdated, refresh, uploadFiles, retry, remove }),
    [invoices, stats, health, loading, connectionError, lastUpdated, refresh, uploadFiles, retry, remove],
  )
  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>
}

export function useInvoiceStore() {
  const ctx = useContext(StoreContext)
  if (!ctx) throw new Error('useInvoiceStore must be used inside InvoiceStoreProvider')
  return ctx
}
