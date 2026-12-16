import { AnimatePresence, motion } from 'framer-motion'
import { Braces, ExternalLink, FileSpreadsheet, Info, LoaderCircle, RotateCcw, Trash2, TriangleAlert, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import JsonViewer from '../components/JsonViewer'
import { FileBadge, StatusBadge } from '../components/ui'
import { api, downloadFile, type InvoiceDetail, type InvoiceSummary, type JsonValue } from '../lib/api'
import { displayValue, formatAmount, formatBytes, formatDate, formatDuration, humanize, withExtension } from '../lib/format'
import { useInvoiceStore } from '../lib/store'

const PRIMARY_FIELDS: [string, string][] = [
  ['document_type', 'Document type'],
  ['document_number', 'Document number'],
  ['document_date', 'Invoice date'],
  ['seller_name', 'Seller name'],
  ['buyer_name', 'Buyer name'],
  ['currency', 'Currency'],
]
const AMOUNT_FIELDS: [string, string][] = [
  ['subtotal_amount', 'Subtotal'],
  ['discount_amount', 'Discount'],
  ['tax_amount', 'Tax amount'],
  ['total_amount', 'Total amount'],
]
const SHOWN = new Set([...PRIMARY_FIELDS, ...AMOUNT_FIELDS].map(([k]) => k))

type Tab = 'details' | 'json' | 'log'

export default function InvoiceDetailPanel({ summary, missingId, onClose }: { summary?: InvoiceSummary; missingId?: string; onClose: () => void }) {
  const open = !!summary || !!missingId
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div className="fixed inset-0 z-40 bg-ink/20 backdrop-blur-[2px]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-label="Invoice details"
            className="fixed inset-y-0 right-0 z-50 flex w-full max-w-2xl flex-col border-l border-line bg-canvas shadow-2xl"
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', stiffness: 340, damping: 36 }}
          >
            {summary ? (
              <PanelBody key={summary.id} summary={summary} onClose={onClose} />
            ) : (
              <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
                <p className="font-bold">Invoice not found</p>
                <p className="mt-1 text-sm text-muted">It may have been deleted.</p>
                <button type="button" className="btn-ghost mt-4" onClick={onClose}>
                  Close
                </button>
              </div>
            )}
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  )
}

function PanelBody({ summary, onClose }: { summary: InvoiceSummary; onClose: () => void }) {
  const { retry, remove } = useInvoiceStore()
  const [detail, setDetail] = useState<InvoiceDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>(summary.status === 'failed' ? 'log' : 'details')
  const [busy, setBusy] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  // Re-fetch whenever the pipeline status changes (e.g. processing -> success).
  useEffect(() => {
    let cancelled = false
    api
      .detail(summary.id)
      .then((d) => !cancelled && (setDetail(d), setError(null)))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [summary.id, summary.status, summary.stage])

  async function act(name: string, fn: () => Promise<void>) {
    setBusy(name)
    setMessage(null)
    try {
      await fn()
    } catch (e) {
      setMessage((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const doc = detail?.data?.document ?? {}
  const currency = doc.currency
  const moreFields = Object.entries(doc).filter(([k]) => !SHOWN.has(k))
  const report = detail?.report
  const warnings = (report?.type_warnings.length ?? 0) + (report?.invented_keys.length ?? 0) + (report?.dropped_columns.length ?? 0) + (report?.review_notes?.length ?? 0)
  const jsonOutput: JsonValue | null = detail?.data
    ? ({ source_file: summary.filename, ...detail.data } as unknown as JsonValue)
    : null

  return (
    <>
      {/* Header */}
      <div className="border-b border-line bg-white px-5 py-4 sm:px-6">
        <div className="flex items-start gap-3">
          <FileBadge kind={summary.kind} className="h-11 w-11 rounded-2xl text-[10px]" />
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-lg font-extrabold" title={summary.filename}>
              {summary.filename}
            </h2>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
              <StatusBadge status={summary.status} warnings={summary.warning_count} />
              <span>{formatBytes(summary.size_bytes)}</span>
              <span>·</span>
              <span>Uploaded {formatDate(summary.uploaded_at)}</span>
              {summary.attempts > 1 && <span>· attempt {summary.attempts}</span>}
            </div>
          </div>
          <button type="button" onClick={onClose} className="grid h-9 w-9 shrink-0 place-items-center rounded-full hover:bg-canvas" aria-label="Close details">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {summary.has_excel ? (
            <button
              type="button"
              className="btn-primary py-2"
              disabled={busy === 'excel'}
              onClick={() => act('excel', () => downloadFile(summary.id, 'excel', withExtension(summary.filename, '.xlsx')))}
            >
              {busy === 'excel' ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <FileSpreadsheet className="h-4 w-4" />} Download Excel
            </button>
          ) : (
            <span className="inline-flex items-center gap-2 rounded-full bg-white px-4 py-2 text-xs font-semibold text-muted ring-1 ring-line">
              <FileSpreadsheet className="h-4 w-4" />
              {summary.status === 'failed' ? 'No Excel — processing failed' : 'Excel available after processing'}
            </span>
          )}
          {summary.has_excel && (
            <button type="button" className="btn-ghost py-2" disabled={busy === 'json'} onClick={() => act('json', () => downloadFile(summary.id, 'json', withExtension(summary.filename, '.json')))}>
              <Braces className="h-4 w-4" /> Download JSON
            </button>
          )}
          <a href={api.originalUrl(summary.id)} target="_blank" rel="noreferrer" className="btn-ghost py-2">
            <ExternalLink className="h-4 w-4" /> Original {summary.kind === 'image' ? 'image' : 'PDF'}
          </a>
          {summary.status === 'failed' && (
            <button type="button" className="btn-soft py-2" disabled={busy === 'retry'} onClick={() => act('retry', () => retry(summary.id))}>
              {busy === 'retry' ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <RotateCcw className="h-4 w-4" />} Retry processing
            </button>
          )}
          {(summary.status === 'success' || summary.status === 'failed') &&
            (confirmDelete ? (
              <span className="inline-flex items-center gap-2 rounded-full bg-coral-soft px-3 py-1 text-xs font-semibold text-coral-dark">
                Delete this invoice and its outputs?
                <button
                  type="button"
                  className="rounded-full bg-coral-dark px-2.5 py-1 text-white"
                  onClick={() =>
                    act('delete', async () => {
                      await remove(summary.id)
                      onClose()
                    })
                  }
                >
                  Delete
                </button>
                <button type="button" className="underline" onClick={() => setConfirmDelete(false)}>
                  Cancel
                </button>
              </span>
            ) : (
              <button type="button" className="btn-ghost py-2 hover:!border-coral/50 hover:!text-coral-dark" onClick={() => setConfirmDelete(true)}>
                <Trash2 className="h-4 w-4" /> Delete
              </button>
            ))}
        </div>
        {message && <p className="mt-3 rounded-xl bg-coral-soft px-3 py-2 text-sm text-coral-dark">{message}</p>}

        <div className="mt-4 flex gap-1 rounded-full bg-canvas p-1 text-sm">
          {(
            [
              ['details', 'Details'],
              ['json', 'JSON'],
              ['log', summary.status === 'failed' ? 'Error & log' : 'Pipeline log'],
            ] as [Tab, string][]
          ).map(([t, label]) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={`flex-1 rounded-full px-3 py-1.5 font-semibold transition ${tab === t ? 'bg-white text-ink shadow-sm' : 'text-muted hover:text-ink'}`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Body */}
      <div className="flex-1 space-y-5 overflow-y-auto p-5 sm:p-6">
        {error && <p className="rounded-2xl bg-coral-soft p-4 text-sm text-coral-dark">{error}</p>}
        {!detail && !error && (
          <div className="space-y-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-20 animate-pulse rounded-2xl bg-white" />
            ))}
          </div>
        )}

        {detail && tab === 'details' && (
          <>
            {(summary.status === 'processing' || summary.status === 'queued') && (
              <div className="card flex items-center gap-3 p-4">
                <LoaderCircle className="h-5 w-5 animate-spin text-primary" />
                <div>
                  <p className="text-sm font-semibold">{summary.stage}</p>
                  <p className="text-xs text-muted">Extracted fields will appear here when the pipeline finishes.</p>
                </div>
              </div>
            )}
            {summary.status === 'failed' && <FailureCard detail={detail} />}
            {detail.ocr_pages.length > 0 && <OcrSection detail={detail} />}

            {detail.data_error && <p className="rounded-2xl bg-coral-soft p-4 text-sm text-coral-dark">{detail.data_error}</p>}

            {detail.data && (
              <>
                {warnings > 0 && (
                  <div className="flex gap-3 rounded-2xl border border-[#f6d58e] bg-[#fff9ec] p-4 text-sm">
                    <TriangleAlert className="h-5 w-5 shrink-0 text-[#b7791f]" />
                    <p>
                      <span className="font-semibold">Extraction completed with {warnings} warning{warnings === 1 ? '' : 's'}.</span>{' '}
                      <span className="text-muted">Some values may need manual review — see the quality report below.</span>
                    </p>
                  </div>
                )}

                <section className="card p-5">
                  <h3 className="text-sm font-bold uppercase tracking-wider text-muted">Document</h3>
                  <dl className="mt-4 grid gap-x-6 gap-y-4 sm:grid-cols-2">
                    <Field label="Original filename" value={summary.filename} />
                    <Field label="Validation" value={warnings ? `${warnings} value${warnings === 1 ? '' : 's'} to check` : 'No problems found'} />
                    <Field label="Processing status" value={summary.status === 'success' ? `Success · ${formatDuration(summary.elapsed_seconds)}` : summary.status} />
                    {PRIMARY_FIELDS.filter(([k]) => doc[k] != null).map(([k, label]) => (
                      <Field key={k} label={label} value={displayValue(doc[k])} />
                    ))}
                  </dl>
                </section>

                {AMOUNT_FIELDS.some(([k]) => doc[k] != null) && (
                  <section className="grid gap-3 sm:grid-cols-2">
                    {AMOUNT_FIELDS.filter(([k]) => doc[k] != null).map(([k, label]) => (
                      <div key={k} className={`rounded-2xl p-4 ${k === 'total_amount' ? 'bg-gradient-to-br from-primary to-[#7f9ff2] text-white' : 'card'}`}>
                        <p className={`text-xs font-semibold ${k === 'total_amount' ? 'text-white/80' : 'text-muted'}`}>{label}</p>
                        <p className="mt-1 font-display text-2xl font-extrabold">{formatAmount(doc[k], currency)}</p>
                      </div>
                    ))}
                  </section>
                )}

                {moreFields.length > 0 && (
                  <section className="card p-5">
                    <h3 className="text-sm font-bold uppercase tracking-wider text-muted">More extracted fields</h3>
                    <dl className="mt-4 grid gap-x-6 gap-y-4 sm:grid-cols-2">
                      {moreFields.map(([k, v]) => (
                        <Field key={k} label={humanize(k)} value={displayValue(v)} />
                      ))}
                    </dl>
                  </section>
                )}

                <section className="card overflow-hidden">
                  <h3 className="border-b border-line px-5 py-3.5 text-sm font-bold uppercase tracking-wider text-muted">
                    Line items <span className="ml-1 rounded-full bg-canvas px-2 py-0.5 text-xs">{detail.data.line_items.length}</span>
                  </h3>
                  {detail.data.line_items.length === 0 ? (
                    <p className="p-5 text-sm text-muted">No line items were extracted for this document.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm">
                        <thead className="bg-canvas/60 text-left text-xs text-muted">
                          <tr>
                            <th className="px-4 py-2.5 font-semibold">Description</th>
                            <th className="px-3 py-2.5 text-right font-semibold">Qty</th>
                            <th className="px-3 py-2.5 font-semibold">Unit</th>
                            <th className="px-3 py-2.5 text-right font-semibold">Rate</th>
                            <th className="px-4 py-2.5 text-right font-semibold">Amount</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-line">
                          {detail.data.line_items.map((item, i) => (
                            <tr key={i}>
                              <td className="min-w-[180px] px-4 py-2.5">
                                {displayValue(item.item_description)}
                                {item.item_code != null && <span className="ml-1.5 text-xs text-muted">({displayValue(item.item_code)})</span>}
                              </td>
                              <td className="px-3 py-2.5 text-right">{displayValue(item.quantity)}</td>
                              <td className="px-3 py-2.5 text-muted">{displayValue(item.unit)}</td>
                              <td className="whitespace-nowrap px-3 py-2.5 text-right">{displayValue(item.rate)}</td>
                              <td className="whitespace-nowrap px-4 py-2.5 text-right font-semibold">{displayValue(item.line_amount)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>

                {report && (
                  <section className="card p-5">
                    <h3 className="flex items-center gap-2 text-sm font-bold uppercase tracking-wider text-muted">
                      <Info className="h-4 w-4" /> Quality report
                    </h3>
                    <div className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                      <Mini label="Model" value={report.model ?? '—'} />
                      <Mini label="Records" value={displayValue(report.record_count)} />
                      <Mini label="Excel rows" value={displayValue(report.excel_row_count)} />
                      <Mini label="Duration" value={formatDuration(report.elapsed_seconds)} />
                    </div>
                    {warnings === 0 ? (
                      <p className="mt-4 text-sm text-mint-dark">No type warnings, unexpected keys or dropped columns were logged.</p>
                    ) : (
                      <ul className="mt-4 space-y-1.5 text-xs">
                        {report.review_notes?.map((note, i) => (
                          <li key={`n${i}`} className="rounded-lg bg-[#fff9ec] px-3 py-2">
                            check: {note}
                          </li>
                        ))}
                        {report.type_warnings.map((w, i) => (
                          <li key={`t${i}`} className="rounded-lg bg-[#fff9ec] px-3 py-2 font-mono">
                            type warning: {JSON.stringify(w)}
                          </li>
                        ))}
                        {report.invented_keys.map((w, i) => (
                          <li key={`k${i}`} className="rounded-lg bg-lavender-soft px-3 py-2 font-mono">
                            unexpected key: {JSON.stringify(w)}
                          </li>
                        ))}
                        {report.dropped_columns.map((w, i) => (
                          <li key={`d${i}`} className="rounded-lg bg-canvas px-3 py-2 font-mono">
                            dropped column: {JSON.stringify(w)}
                          </li>
                        ))}
                      </ul>
                    )}
                  </section>
                )}
              </>
            )}
          </>
        )}

        {detail && tab === 'json' &&
          (jsonOutput ? (
            <>
              <p className="text-xs text-muted">
                Normalized output read from the final Excel file the pipeline generated (fixed schema, typed numbers and dates). This is not the raw model response.
              </p>
              <JsonViewer value={jsonOutput} onDownload={() => act('json', () => downloadFile(summary.id, 'json', withExtension(summary.filename, '.json')))} />
            </>
          ) : (
            <div className="card p-6 text-center text-sm text-muted">
              <Braces className="mx-auto mb-2 h-6 w-6" />
              {summary.status === 'failed' ? 'No JSON output — the pipeline did not complete for this invoice.' : 'JSON will be available once processing completes.'}
            </div>
          ))}

        {detail && tab === 'log' && (
          <>
            {summary.status === 'failed' && <FailureCard detail={detail} />}
            <section className="card overflow-hidden">
              <h3 className="flex items-center justify-between border-b border-line px-5 py-3 text-sm font-bold">
                Pipeline output (last lines)
                <span className="text-xs font-normal text-muted">{formatDuration(detail.elapsed_seconds)}</span>
              </h3>
              <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap break-words bg-[#fcfcfa] p-4 font-mono text-[11.5px] leading-5 text-ink/80">
                {detail.log_tail || 'No log output yet.'}
              </pre>
            </section>
          </>
        )}
      </div>
    </>
  )
}

const STAGE_LABELS: [string, string][] = [
  ['image_preprocessing', 'Image preparation'],
  ['ocr', 'OCR'],
  ['llm', 'AI extraction'],
  ['excel_generation', 'Excel'],
]

/** The text OCR read from the picture, so it can be compared with the original. */
function OcrSection({ detail }: { detail: InvoiceDetail }) {
  const unsure = detail.ocr_pages.reduce((n, p) => n + p.low_confidence_lines + p.unreadable_lines, 0)
  const scores = detail.ocr_pages.flatMap((p) => (p.confidence == null ? [] : [p.confidence]))
  const average = scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : null
  const times = STAGE_LABELS.filter(([k]) => detail.stage_seconds[k] != null)
  return (
    <section className="card p-5">
      <h3 className="text-sm font-bold uppercase tracking-wider text-muted">OCR</h3>
      <p className="mt-2 text-sm">
        {detail.ocr_pages.length} page{detail.ocr_pages.length === 1 ? '' : 's'} read from pictures
        {average != null && `, engine confidence ${(average * 100).toFixed(0)}%`}
        {unsure > 0 ? `. ${unsure} line${unsure === 1 ? ' was' : 's were'} hard to read.` : '.'}
      </p>
      {times.length > 0 && (
        <p className="mt-1 text-xs text-muted">{times.map(([k, label]) => `${label} ${formatDuration(detail.stage_seconds[k])}`).join(' · ')}</p>
      )}
      {detail.extracted_text && (
        <details className="mt-3">
          <summary className="cursor-pointer text-sm font-semibold text-primary">Show OCR text</summary>
          <pre className="mt-3 max-h-[420px] overflow-auto rounded-2xl bg-canvas p-4 font-mono text-[11.5px] leading-5 text-ink/80">{detail.extracted_text}</pre>
        </details>
      )}
    </section>
  )
}

function FailureCard({ detail }: { detail: InvoiceDetail }) {
  return (
    <div className="rounded-2xl border border-coral/40 bg-coral-soft/60 p-4">
      <p className="flex items-center gap-2 font-semibold text-coral-dark">
        <TriangleAlert className="h-4 w-4" /> {detail.failure_reason}
      </p>
      <p className="mt-2 text-xs font-semibold uppercase tracking-wider text-muted">Error message</p>
      <p className="mt-1 break-words font-mono text-xs text-ink">{detail.error}</p>
      <p className="mt-2 text-xs text-muted">Failed {formatDate(detail.finished_at)}</p>
    </div>
  )
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-semibold text-muted">{label}</dt>
      <dd className="mt-0.5 break-words text-[15px] font-medium">{value}</dd>
    </div>
  )
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-canvas px-3 py-2">
      <p className="text-[11px] text-muted">{label}</p>
      <p className="truncate font-semibold" title={value}>
        {value}
      </p>
    </div>
  )
}

