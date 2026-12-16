export function formatBytes(bytes: number | null | undefined) {
  if (bytes == null) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

export function formatDate(iso: string | null | undefined, withTime = true) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    ...(withTime ? { hour: '2-digit', minute: '2-digit' } : {}),
  })
}

export function formatDuration(seconds: number | null | undefined) {
  if (seconds == null) return '—'
  if (seconds < 60) return `${seconds.toFixed(1)} s`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return `${m} min ${s} s`
}

/** Show an amount as extracted. Numbers get grouping; strings are shown untouched. */
export function formatAmount(value: unknown, currency?: unknown) {
  if (value === null || value === undefined || value === '') return '—'
  const cur = typeof currency === 'string' && currency.trim() ? currency.trim() : ''
  if (typeof value === 'number') {
    const n = value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    return cur ? `${cur} ${n}` : n
  }
  return cur ? `${cur} ${String(value)}` : String(value)
}

export function humanize(key: string) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function displayValue(value: unknown) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'number') return value.toLocaleString(undefined, { maximumFractionDigits: 4 })
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** invoice.pdf or invoice.jpg -> invoice.xlsx */
export function withExtension(filename: string, extension: string) {
  return filename.replace(/\.[^.]+$/, '') + extension
}
