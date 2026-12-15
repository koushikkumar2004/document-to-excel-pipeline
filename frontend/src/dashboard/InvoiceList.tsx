import { ArrowUpDown, ChevronRight, CircleCheck, CloudUpload, History, LoaderCircle, RotateCcw, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { EmptyState, StatusBadge } from '../components/ui'
import type { InvoiceStatus, InvoiceSummary } from '../lib/api'
import { formatAmount, formatDate } from '../lib/format'
import { navigate } from '../lib/router'
import { useInvoiceStore } from '../lib/store'
import InvoiceDetailPanel from './InvoiceDetailPanel'

type SortKey = 'uploaded_at' | 'filename' | 'status'
const PAGE_SIZE = 15

export default function InvoiceList({ mode, selectedId }: { mode: 'all' | 'failed'; selectedId?: string }) {
  const { invoices, loading, retry } = useInvoiceStore()
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState<'all' | InvoiceStatus>('all')
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'uploaded_at', dir: -1 })
  const [page, setPage] = useState(0)
  const [retrying, setRetrying] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const base = mode === 'failed' ? '/app/failed' : '/app/invoices'

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase()
    return invoices
      .filter((i) => (mode === 'failed' ? i.status === 'failed' : status === 'all' || i.status === status))
      .filter((i) => !q || i.filename.toLowerCase().includes(q))
      .sort((a, b) => {
        const av = String(a[sort.key] ?? '')
        const bv = String(b[sort.key] ?? '')
        return av.localeCompare(bv) * sort.dir
      })
  }, [invoices, mode, status, query, sort])

  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE))
  const current = Math.min(page, pageCount - 1)
  const visible = rows.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE)
  const selected = selectedId ? invoices.find((i) => i.id === selectedId) : undefined

  function toggleSort(key: SortKey) {
    setSort((s) => (s.key === key ? { key, dir: s.dir === 1 ? -1 : 1 } : { key, dir: key === 'uploaded_at' ? -1 : 1 }))
  }

  async function doRetry(inv: InvoiceSummary) {
    setActionError(null)
    setRetrying(inv.id)
    try {
      await retry(inv.id)
    } catch (err) {
      setActionError((err as Error).message)
    } finally {
      setRetrying(null)
    }
  }

  const SortBtn = ({ k, children }: { k: SortKey; children: React.ReactNode }) => (
    <button type="button" onClick={() => toggleSort(k)} className="inline-flex items-center gap-1 hover:text-ink">
      {children}
      <ArrowUpDown className={`h-3.5 w-3.5 ${sort.key === k ? 'text-primary' : 'opacity-40'}`} />
    </button>
  )

  const isEmptyStore = !loading && (mode === 'failed' ? invoices.every((i) => i.status !== 'failed') : invoices.length === 0)

  return (
    <div className="card overflow-hidden">
      {!isEmptyStore && (
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <label className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
            <input
              className="input pl-10"
              placeholder="Search by filename…"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                setPage(0)
              }}
              aria-label="Search by filename"
            />
          </label>
          {mode === 'all' && (
            <div className="flex gap-1 overflow-x-auto rounded-full bg-canvas p-1">
              {(['all', 'success', 'processing', 'queued', 'failed'] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => {
                    setStatus(s)
                    setPage(0)
                  }}
                  className={`whitespace-nowrap rounded-full px-3.5 py-1.5 text-xs font-semibold capitalize transition ${
                    status === s ? 'bg-white text-ink shadow-sm' : 'text-muted hover:text-ink'
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {actionError && <p className="border-b border-line bg-coral-soft px-4 py-2.5 text-sm text-coral-dark">{actionError}</p>}

      {loading ? (
        <div className="space-y-3 p-5">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-12 animate-pulse rounded-2xl bg-canvas" />
          ))}
        </div>
      ) : isEmptyStore ? (
        mode === 'failed' ? (
          <EmptyState icon={CircleCheck} title="No failed documents. Great work!" text="Invoices that the pipeline cannot process will appear here together with the actual error message." />
        ) : (
          <EmptyState
            icon={History}
            title="Your invoice history will appear here"
            text="No invoices yet. Upload your first invoice to get started."
            action={
              <button type="button" className="btn-primary" onClick={() => navigate('/app/upload')}>
                <CloudUpload className="h-4 w-4" /> Upload invoice
              </button>
            }
          />
        )
      ) : rows.length === 0 ? (
        <EmptyState icon={Search} title="No matching invoices" text="Try a different filename or status filter." />
      ) : (
        <>
          {/* Desktop table */}
          <div className="hidden overflow-x-auto md:block">
            <table className="w-full text-sm">
              <thead className="bg-canvas/60 text-left text-xs font-semibold uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-5 py-3">
                    <SortBtn k="filename">Invoice file</SortBtn>
                  </th>
                  {mode === 'all' ? (
                    <>
                      <th className="px-4 py-3">Document no.</th>
                      <th className="px-4 py-3">
                        <SortBtn k="uploaded_at">Uploaded</SortBtn>
                      </th>
                      <th className="px-4 py-3">
                        <SortBtn k="status">Status</SortBtn>
                      </th>
                      <th className="px-4 py-3 text-right">Total</th>
                    </>
                  ) : (
                    <>
                      <th className="px-4 py-3">
                        <SortBtn k="uploaded_at">Processed</SortBtn>
                      </th>
                      <th className="px-4 py-3">Error</th>
                    </>
                  )}
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {visible.map((inv) => (
                  <tr
                    key={inv.id}
                    onClick={() => navigate(`${base}/${inv.id}`)}
                    className={`cursor-pointer transition hover:bg-canvas/70 ${selectedId === inv.id ? 'bg-primary-soft/40' : ''}`}
                  >
                    <td className="max-w-[260px] px-5 py-3.5">
                      <div className="flex items-center gap-3">
                        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-coral-soft text-[9px] font-extrabold text-coral-dark">PDF</span>
                        <span className="truncate font-semibold" title={inv.filename}>
                          {inv.filename}
                        </span>
                      </div>
                    </td>
                    {mode === 'all' ? (
                      <>
                        <td className="px-4 py-3.5 text-muted">{inv.document_number ?? '—'}</td>
                        <td className="whitespace-nowrap px-4 py-3.5 text-muted">{formatDate(inv.uploaded_at)}</td>
                        <td className="px-4 py-3.5">
                          <StatusBadge status={inv.status} warnings={inv.warning_count} />
                          {(inv.status === 'processing' || inv.status === 'queued') && <p className="mt-1 text-[11px] text-muted">{inv.stage}</p>}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3.5 text-right font-semibold">{formatAmount(inv.total_amount, inv.currency)}</td>
                      </>
                    ) : (
                      <>
                        <td className="whitespace-nowrap px-4 py-3.5 text-muted">{formatDate(inv.finished_at ?? inv.uploaded_at)}</td>
                        <td className="max-w-[360px] px-4 py-3.5">
                          <p className="font-semibold text-coral-dark">{inv.failure_reason}</p>
                          <p className="mt-0.5 truncate font-mono text-xs text-muted" title={inv.error ?? ''}>
                            {inv.error}
                          </p>
                        </td>
                      </>
                    )}
                    <td className="px-5 py-3.5 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        {inv.status === 'failed' && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              doRetry(inv)
                            }}
                            disabled={retrying === inv.id}
                            className="inline-flex items-center gap-1 rounded-full bg-coral-soft px-3 py-1.5 text-xs font-semibold text-coral-dark hover:bg-[#ffe3da] disabled:opacity-50"
                          >
                            {retrying === inv.id ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw className="h-3.5 w-3.5" />} Retry
                          </button>
                        )}
                        <span className="inline-flex items-center gap-0.5 rounded-full px-2 py-1.5 text-xs font-semibold text-primary">
                          Details <ChevronRight className="h-3.5 w-3.5" />
                        </span>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Mobile cards */}
          <ul className="divide-y divide-line md:hidden">
            {visible.map((inv) => (
              <li key={inv.id}>
                <button type="button" onClick={() => navigate(`${base}/${inv.id}`)} className="w-full p-4 text-left">
                  <div className="flex items-start gap-3">
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-coral-soft text-[9px] font-extrabold text-coral-dark">PDF</span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold">{inv.filename}</p>
                      <p className="text-xs text-muted">{formatDate(inv.uploaded_at)}</p>
                    </div>
                    <ChevronRight className="h-4 w-4 shrink-0 text-muted" />
                  </div>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 pl-12">
                    <StatusBadge status={inv.status} warnings={inv.warning_count} />
                    {inv.status === 'success' && <span className="text-sm font-semibold">{formatAmount(inv.total_amount, inv.currency)}</span>}
                  </div>
                  {inv.status === 'failed' && <p className="mt-2 pl-12 text-xs text-coral-dark">{inv.failure_reason}</p>}
                </button>
              </li>
            ))}
          </ul>

          {pageCount > 1 && (
            <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-muted">
              <span>
                {current * PAGE_SIZE + 1}–{Math.min(rows.length, (current + 1) * PAGE_SIZE)} of {rows.length}
              </span>
              <div className="flex gap-2">
                <button type="button" className="btn-ghost px-3 py-1.5" disabled={current === 0} onClick={() => setPage(current - 1)}>
                  Previous
                </button>
                <button type="button" className="btn-ghost px-3 py-1.5" disabled={current >= pageCount - 1} onClick={() => setPage(current + 1)}>
                  Next
                </button>
              </div>
            </div>
          )}
        </>
      )}

      <InvoiceDetailPanel summary={selected} missingId={selectedId && !selected && !loading ? selectedId : undefined} onClose={() => navigate(base)} />
    </div>
  )
}
