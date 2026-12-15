import { AnimatePresence, motion } from 'framer-motion'
import { ArrowRight, CircleCheck, CloudUpload, Download, FileText, LoaderCircle, TriangleAlert, X } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'
import { downloadFile } from '../lib/api'
import { formatBytes } from '../lib/format'
import { navigate } from '../lib/router'
import { useInvoiceStore } from '../lib/store'
import { ConnectionNotice, StatusBadge } from './ui'

const MAX_BYTES = 25 * 1024 * 1024

interface Rejected {
  name: string
  reason: string
}

/**
 * Drag-and-drop PDF upload connected to POST /api/invoices.
 * Multiple PDFs are supported: the API queues them and processes one at a time.
 */
export default function UploadPanel({ variant = 'landing' }: { variant?: 'landing' | 'dashboard' }) {
  const { uploadFiles, invoices, connectionError } = useInvoiceStore()
  const inputRef = useRef<HTMLInputElement>(null)
  const [files, setFiles] = useState<File[]>([])
  const [rejected, setRejected] = useState<Rejected[]>([])
  const [dragging, setDragging] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [uploadErrors, setUploadErrors] = useState<Rejected[]>([])
  const [submittedIds, setSubmittedIds] = useState<string[]>([])
  const [downloadError, setDownloadError] = useState<string | null>(null)

  function addFiles(list: FileList | null) {
    if (!list) return
    const accepted: File[] = []
    const bad: Rejected[] = []
    for (const file of Array.from(list)) {
      const isPdf = file.name.toLowerCase().endsWith('.pdf') && (file.type === '' || file.type === 'application/pdf')
      if (!isPdf) bad.push({ name: file.name, reason: 'Not a PDF file' })
      else if (file.size === 0) bad.push({ name: file.name, reason: 'File is empty' })
      else if (file.size > MAX_BYTES) bad.push({ name: file.name, reason: 'Larger than 25 MB' })
      else accepted.push(file)
    }
    setRejected(bad)
    setFiles((prev) => {
      const key = (f: File) => `${f.name}:${f.size}:${f.lastModified}`
      const seen = new Set(prev.map(key))
      return [...prev, ...accepted.filter((f) => !seen.has(key(f)))]
    })
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    addFiles(e.dataTransfer.files)
  }

  async function submit() {
    if (!files.length || submitting) return
    setSubmitting(true)
    setUploadErrors([])
    try {
      const { created, errors } = await uploadFiles(files)
      setSubmittedIds((prev) => [...created.map((c) => c.id), ...prev])
      setUploadErrors(errors.map((e) => ({ name: e.name, reason: e.message })))
      const failedNames = new Set(errors.map((e) => e.name))
      setFiles((prev) => prev.filter((f) => failedNames.has(f.name)))
    } finally {
      setSubmitting(false)
    }
  }

  async function download(id: string, name: string) {
    setDownloadError(null)
    try {
      await downloadFile(id, 'excel', name.replace(/\.pdf$/i, '.xlsx'))
    } catch (err) {
      setDownloadError((err as Error).message)
    }
  }

  const tracked = submittedIds
    .map((id) => invoices.find((i) => i.id === id))
    .filter((i): i is NonNullable<typeof i> => !!i)

  return (
    <div className="space-y-5">
      {connectionError && <ConnectionNotice message={connectionError} compact={variant === 'landing'} />}

      <motion.div
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        animate={{ scale: dragging ? 1.01 : 1 }}
        className={`relative overflow-hidden rounded-3xl border-2 border-dashed p-8 text-center transition-colors sm:p-10 ${
          dragging ? 'border-primary bg-primary-soft/60' : 'border-[#dcdfe6] bg-gradient-to-b from-white to-canvas'
        }`}
      >
        <div className="mx-auto grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-primary-soft to-lavender-soft">
          <CloudUpload className="h-8 w-8 text-primary" />
        </div>
        <p className="mt-4 font-display text-lg font-bold">Drag & drop your PDF invoices here</p>
        <p className="mt-1 text-sm text-muted">Text-based PDFs, up to 25 MB each. Several files are processed one after another.</p>
        <button type="button" className="btn-ghost mt-5" onClick={() => inputRef.current?.click()}>
          Browse files
        </button>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          className="sr-only"
          onChange={(e) => {
            addFiles(e.target.files)
            e.target.value = ''
          }}
        />
      </motion.div>

      <AnimatePresence initial={false}>
        {rejected.map((r) => (
          <motion.p
            key={`rej-${r.name}`}
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            className="flex items-center gap-2 text-sm text-coral-dark"
          >
            <TriangleAlert className="h-4 w-4 shrink-0" /> <span className="truncate font-medium">{r.name}</span> — {r.reason}
          </motion.p>
        ))}
      </AnimatePresence>

      {files.length > 0 && (
        <div className="space-y-2">
          <AnimatePresence initial={false}>
            {files.map((f) => (
              <motion.div
                key={`${f.name}:${f.size}:${f.lastModified}`}
                layout
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, x: -12 }}
                className="flex items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3"
              >
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-coral-soft text-[10px] font-extrabold text-coral-dark">PDF</span>
                <div className="min-w-0 flex-1 text-left">
                  <p className="truncate text-sm font-semibold">{f.name}</p>
                  <p className="text-xs text-muted">{formatBytes(f.size)}</p>
                </div>
                <button
                  type="button"
                  aria-label={`Remove ${f.name}`}
                  disabled={submitting}
                  onClick={() => setFiles((prev) => prev.filter((x) => x !== f))}
                  className="grid h-8 w-8 place-items-center rounded-full text-muted transition hover:bg-coral-soft hover:text-coral-dark disabled:opacity-40"
                >
                  <X className="h-4 w-4" />
                </button>
              </motion.div>
            ))}
          </AnimatePresence>
          <button type="button" className="btn-primary w-full py-3 text-base" disabled={submitting || !!connectionError} onClick={submit}>
            {submitting ? (
              <>
                <LoaderCircle className="h-5 w-5 animate-spin" /> Uploading…
              </>
            ) : (
              <>
                Process {files.length > 1 ? `${files.length} invoices` : 'invoice'} <ArrowRight className="h-4 w-4" />
              </>
            )}
          </button>
        </div>
      )}

      {uploadErrors.map((e) => (
        <p key={`up-${e.name}`} className="flex items-center gap-2 rounded-2xl bg-coral-soft px-4 py-3 text-sm text-coral-dark">
          <TriangleAlert className="h-4 w-4 shrink-0" /> Upload of <strong className="truncate">{e.name}</strong> failed: {e.reason}
        </p>
      ))}

      {tracked.length > 0 && (
        <div className="space-y-2.5">
          <p className="text-left text-xs font-semibold uppercase tracking-[0.14em] text-muted">Your uploads · live status from the pipeline</p>
          <AnimatePresence initial={false}>
            {tracked.map((inv) => (
              <motion.div
                key={inv.id}
                layout
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className={`rounded-2xl border bg-white p-4 text-left ${
                  inv.status === 'failed' ? 'border-coral/40' : inv.status === 'success' ? 'border-mint/60' : 'border-line'
                }`}
              >
                <div className="flex flex-wrap items-center gap-3">
                  <FileText className="h-5 w-5 shrink-0 text-muted" />
                  <p className="min-w-0 flex-1 truncate text-sm font-semibold">{inv.filename}</p>
                  <StatusBadge status={inv.status} warnings={inv.warning_count} />
                </div>
                {(inv.status === 'processing' || inv.status === 'queued') && (
                  <div className="mt-3">
                    <p className="text-xs text-muted">{inv.stage}</p>
                    <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-primary-soft">
                      <motion.div
                        className="h-full w-1/3 rounded-full bg-gradient-to-r from-primary to-lavender"
                        animate={{ x: ['-100%', '300%'] }}
                        transition={{ duration: 1.6, repeat: Infinity, ease: 'easeInOut' }}
                      />
                    </div>
                    <p className="mt-2 text-xs text-muted">A local model can take a few minutes per invoice; cloud models are usually much faster.</p>
                  </div>
                )}
                {inv.status === 'success' && (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <p className="flex flex-1 items-center gap-1.5 text-sm text-mint-dark">
                      <CircleCheck className="h-4 w-4" /> Excel generated
                      {inv.warning_count ? ' — review the warnings before use.' : '.'}
                    </p>
                    <button type="button" className="btn-soft py-2" onClick={() => download(inv.id, inv.filename)}>
                      <Download className="h-4 w-4" /> Excel
                    </button>
                    <button type="button" className="btn-ghost py-2" onClick={() => navigate(`/app/invoices/${inv.id}`)}>
                      View details
                    </button>
                  </div>
                )}
                {inv.status === 'failed' && (
                  <div className="mt-3 rounded-xl bg-coral-soft/70 p-3 text-sm">
                    <p className="font-semibold text-coral-dark">{inv.failure_reason}</p>
                    <p className="mt-1 break-words font-mono text-xs text-ink/80">{inv.error}</p>
                    <button type="button" className="mt-2 text-xs font-semibold text-coral-dark underline" onClick={() => navigate(`/app/failed/${inv.id}`)}>
                      Open in Failed Invoices
                    </button>
                  </div>
                )}
              </motion.div>
            ))}
          </AnimatePresence>
          {downloadError && <p className="text-sm text-coral-dark">{downloadError}</p>}
        </div>
      )}
    </div>
  )
}
