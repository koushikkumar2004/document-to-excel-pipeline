import { AnimatePresence, motion } from 'framer-motion'
import { ArrowRight, Camera, CircleCheck, CloudUpload, Download, FileText, ImageUp, LoaderCircle, RefreshCw, TriangleAlert, X } from 'lucide-react'
import { useEffect, useRef, useState, type DragEvent } from 'react'
import { downloadFile } from '../lib/api'
import { formatBytes, formatDuration, withExtension } from '../lib/format'
import { navigate } from '../lib/router'
import { useInvoiceStore } from '../lib/store'
import CameraCapture, { cameraSupported } from './CameraCapture'
import { ConnectionNotice, FileBadge, StatusBadge } from './ui'

const MAX_BYTES = 25 * 1024 * 1024
const IMAGE_NAME = /\.(jpe?g|png|webp|bmp|tiff?)$/i

type Mode = 'pdf' | 'image'

const MODES: Record<Mode, { label: string; heading: string; hint: string; accept: string }> = {
  pdf: {
    label: 'Upload PDF Invoice',
    heading: 'Drag & drop your PDF invoices here',
    hint: 'Up to 25 MB each. Scanned PDFs are read with OCR. Several files are processed one after another.',
    accept: 'application/pdf,.pdf',
  },
  image: {
    label: 'Upload Image / Scan Invoice',
    heading: 'Drag & drop invoice images here',
    hint: 'JPG, PNG, WebP, BMP or TIFF, up to 25 MB each. Every image is processed as its own invoice.',
    accept: 'image/jpeg,image/png,image/webp,image/bmp,image/tiff,.jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff',
  },
}

const fileKey = (f: File) => `${f.name}:${f.size}:${f.lastModified}`

/** Why a file cannot be added in this mode, or null when it is fine. The server checks again. */
function rejection(file: File, mode: Mode): string | null {
  const isPdf = file.name.toLowerCase().endsWith('.pdf') && (file.type === '' || file.type === 'application/pdf')
  if (mode === 'pdf' && !isPdf) return IMAGE_NAME.test(file.name) ? 'This is an image: use “Upload Image / Scan Invoice”' : 'Not a PDF file'
  if (mode === 'image' && isPdf) return 'This is a PDF: use “Upload PDF Invoice”'
  if (mode === 'image' && /\.hei[cf]$/i.test(file.name)) return 'HEIC photos are not supported: save it as JPG first'
  if (mode === 'image' && !IMAGE_NAME.test(file.name)) return 'Not a supported image (JPG, PNG, WebP, BMP, TIFF)'
  if (file.size === 0) return 'File is empty'
  if (file.size > MAX_BYTES) return 'Larger than 25 MB'
  return null
}

/** Preview of a chosen image; falls back to a badge for types a browser cannot show (TIFF). */
function Thumbnail({ file }: { file: File }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    const next = URL.createObjectURL(file)
    setUrl(next)
    return () => URL.revokeObjectURL(next)
  }, [file])
  if (!url) return <FileBadge kind="image" className="h-20 w-16 rounded-xl text-[10px]" />
  return (
    <a href={url} target="_blank" rel="noreferrer" title="Open full size" className="shrink-0">
      <img src={url} alt={`Preview of ${file.name}`} onError={() => setUrl(null)} className="h-20 w-16 rounded-xl border border-line bg-canvas object-cover object-top" />
    </a>
  )
}

interface Rejected {
  name: string
  reason: string
}

/**
 * PDF upload and image upload / camera scan, both connected to POST /api/invoices.
 * Multiple files are supported: the API queues them and processes one at a time.
 */
export default function UploadPanel({ variant = 'landing' }: { variant?: 'landing' | 'dashboard' }) {
  const { uploadFiles, invoices, connectionError } = useInvoiceStore()
  const inputRef = useRef<HTMLInputElement>(null)
  const replaceRef = useRef<HTMLInputElement>(null)
  const [mode, setMode] = useState<Mode>('pdf')
  const [chosen, setChosen] = useState<Record<Mode, File[]>>({ pdf: [], image: [] })
  const files = chosen[mode]
  const setFiles = (change: (prev: File[]) => File[]) => setChosen((all) => ({ ...all, [mode]: change(all[mode]) }))
  const [replacing, setReplacing] = useState<File | null>(null)
  const [camera, setCamera] = useState(false)
  const [rejected, setRejected] = useState<Rejected[]>([])
  const [dragging, setDragging] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [uploadErrors, setUploadErrors] = useState<Rejected[]>([])
  const [submittedIds, setSubmittedIds] = useState<string[]>([])
  const [downloadError, setDownloadError] = useState<string | null>(null)

  function changeMode(next: Mode) {
    setMode(next)
    setRejected([])
    setCamera(false)
  }

  function addFiles(list: FileList | File[] | null, replaced: File | null = null) {
    if (!list || submitting) return
    const accepted: File[] = []
    const bad: Rejected[] = []
    for (const file of Array.from(list)) {
      const reason = rejection(file, mode)
      if (reason) bad.push({ name: file.name, reason })
      else accepted.push(file)
    }
    setRejected(bad)
    setFiles((prev) => {
      const seen = new Set(prev.map(fileKey))
      const added = accepted.filter((f) => !seen.has(fileKey(f)))
      if (replaced && added.length) return prev.flatMap((f) => (f === replaced ? added : [f]))
      return [...prev, ...added]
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
      await downloadFile(id, 'excel', withExtension(name, '.xlsx'))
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

      <div role="group" aria-label="Input method" className="grid gap-2 sm:grid-cols-2">
        {(Object.keys(MODES) as Mode[]).map((m) => (
          <button
            key={m}
            type="button"
            aria-pressed={mode === m}
            disabled={submitting}
            onClick={() => changeMode(m)}
            className={`flex items-center justify-center gap-2 rounded-2xl border px-4 py-3 text-sm font-semibold transition disabled:opacity-60 ${
              mode === m ? 'border-primary bg-primary-soft/60 text-ink' : 'border-line bg-white text-muted hover:text-ink'
            }`}
          >
            {m === 'pdf' ? <FileText className="h-4 w-4" /> : <ImageUp className="h-4 w-4" />} {MODES[m].label}
          </button>
        ))}
      </div>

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
          {mode === 'pdf' ? <CloudUpload className="h-8 w-8 text-primary" /> : <ImageUp className="h-8 w-8 text-primary" />}
        </div>
        <p className="mt-4 font-display text-lg font-bold">{MODES[mode].heading}</p>
        <p className="mt-1 text-sm text-muted">{MODES[mode].hint}</p>
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          <button type="button" className="btn-ghost" disabled={submitting} onClick={() => inputRef.current?.click()}>
            Browse files
          </button>
          {mode === 'image' && cameraSupported() && (
            <button type="button" className="btn-soft" disabled={submitting} onClick={() => setCamera(true)}>
              <Camera className="h-4 w-4" /> Scan with camera
            </button>
          )}
        </div>
        <input
          ref={inputRef}
          type="file"
          accept={MODES[mode].accept}
          multiple
          tabIndex={-1}
          aria-label="Choose invoice files"
          className="sr-only"
          onChange={(e) => {
            addFiles(e.target.files)
            e.target.value = ''
          }}
        />
        <input
          ref={replaceRef}
          type="file"
          accept={MODES.image.accept}
          tabIndex={-1}
          aria-label="Choose a replacement image"
          className="sr-only"
          onChange={(e) => {
            addFiles(e.target.files, replacing)
            e.target.value = ''
          }}
        />
      </motion.div>

      {camera && (
        <CameraCapture
          onClose={() => setCamera(false)}
          onCapture={(file) => {
            addFiles([file])
            setCamera(false)
          }}
        />
      )}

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
                key={fileKey(f)}
                layout
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, x: -12 }}
                className="flex items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3"
              >
                {mode === 'image' ? <Thumbnail file={f} /> : <FileBadge kind="pdf" />}
                <div className="min-w-0 flex-1 text-left">
                  <p className="truncate text-sm font-semibold">{f.name}</p>
                  <p className="text-xs text-muted">{formatBytes(f.size)}</p>
                </div>
                {mode === 'image' && (
                  <button
                    type="button"
                    aria-label={`Replace ${f.name}`}
                    title="Replace"
                    disabled={submitting}
                    onClick={() => {
                      setReplacing(f)
                      replaceRef.current?.click()
                    }}
                    className="grid h-8 w-8 place-items-center rounded-full text-muted transition hover:bg-primary-soft hover:text-primary disabled:opacity-40"
                  >
                    <RefreshCw className="h-4 w-4" />
                  </button>
                )}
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
                Process {files.length > 1 ? `${files.length} Invoices` : 'Invoice'} <ArrowRight className="h-4 w-4" />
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
                      <CircleCheck className="h-4 w-4" /> Excel generated in {formatDuration(inv.elapsed_seconds)}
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
