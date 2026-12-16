// Service layer for the InvoiceAI API adapter (webapp/api_server.py).
// Every value shown in the UI comes from these calls — nothing is mocked.

export const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export type InvoiceStatus = 'queued' | 'processing' | 'success' | 'failed'

export interface InvoiceSummary {
  id: string
  filename: string
  kind: 'pdf' | 'image'
  size_bytes: number | null
  status: InvoiceStatus
  stage: string | null
  uploaded_at: string | null
  started_at: string | null
  finished_at: string | null
  elapsed_seconds: number | null
  attempts: number
  document_number: string | number | null
  document_type: string | null
  total_amount: number | string | null
  currency: string | null
  warning_count: number | null
  error: string | null
  failure_reason: string | null
  has_excel: boolean
}

export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue }

export interface ExtractedData {
  document: Record<string, JsonValue>
  line_items: Array<Record<string, JsonValue>>
  extra_fields: Record<string, JsonValue>
  row_count: number
}

export interface QualityReport {
  model: string | null
  record_count: number | null
  excel_row_count: number | null
  elapsed_seconds: number | null
  type_warnings: Array<Record<string, JsonValue>>
  review_notes?: string[]
  invented_keys: Array<Record<string, JsonValue> | string>
  dropped_columns: Array<Record<string, JsonValue>>
}

/** How well OCR could read one page. Only present for images and scanned pages. */
export interface OcrPage {
  page: number
  lines: number
  confidence: number | null
  low_confidence_lines: number
  unreadable_lines: number
  rotation: number
}

export interface InvoiceDetail extends InvoiceSummary {
  data: ExtractedData | null
  data_error: string | null
  report: QualityReport | null
  ocr_pages: OcrPage[]
  /** The text OCR read; null when OCR was not used */
  extracted_text: string | null
  stage_seconds: Record<string, number>
  log_tail: string
}

export interface Stats {
  total: number
  success: number
  failed: number
  processing: number
  queued: number
}

export interface Health {
  status: string
  api: boolean
  llm: {
    label: string
    /** true: invoice text stays on this computer; false: it goes to a cloud provider */
    local: boolean
    url: string
    model: string
    reachable: boolean
    model_loaded: boolean | null
    model_state?: string
    available_models?: string[]
    error: string | null
  }
  pdftotext_found: boolean
  config_found: boolean
  queue_length: number
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

/** Thrown when the API server itself cannot be reached. */
export class ConnectionError extends Error {}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, init)
  } catch {
    throw new ConnectionError('Cannot reach the InvoiceAI API server.')
  }
  const text = await response.text()
  let body: unknown = null
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    // Vite's proxy answers 500/502/504 with plain text when the API is down.
    if (response.status >= 500) throw new ConnectionError('Cannot reach the InvoiceAI API server.')
    throw new ApiError('The server returned an unexpected response.', response.status)
  }
  if (!response.ok) {
    const message = (body as { error?: string } | null)?.error
    if (!message && response.status >= 500) throw new ConnectionError('Cannot reach the InvoiceAI API server.')
    throw new ApiError(message || `Request failed (HTTP ${response.status}).`, response.status)
  }
  return body as T
}

export const api = {
  health: () => request<Health>('/api/health'),
  stats: () => request<Stats>('/api/stats'),
  list: () => request<{ invoices: InvoiceSummary[] }>('/api/invoices').then((r) => r.invoices),
  detail: (id: string) => request<InvoiceDetail>(`/api/invoices/${id}`),
  upload: (file: File) =>
    request<InvoiceSummary>(`/api/invoices?filename=${encodeURIComponent(file.name)}`, {
      method: 'POST',
      headers: { 'Content-Type': file.type || 'application/octet-stream' },
      body: file,
    }),
  retry: (id: string) => request<InvoiceSummary>(`/api/invoices/${id}/retry`, { method: 'POST' }),
  remove: (id: string) => request<{ deleted: string }>(`/api/invoices/${id}`, { method: 'DELETE' }),
  originalUrl: (id: string) => `${API_BASE}/api/invoices/${id}/original`,
}

/** Download a generated file. Throws ApiError with the server message if unavailable. */
export async function downloadFile(id: string, kind: 'excel' | 'json', fallbackName: string) {
  let response: Response
  try {
    response = await fetch(`${API_BASE}/api/invoices/${id}/${kind}`)
  } catch {
    throw new ConnectionError('Cannot reach the InvoiceAI API server.')
  }
  if (!response.ok) {
    let message = `Download failed (HTTP ${response.status}).`
    try {
      message = (await response.json()).error || message
    } catch {
      /* keep default */
    }
    throw new ApiError(message, response.status)
  }
  const disposition = response.headers.get('Content-Disposition') || ''
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] || fallbackName
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}
