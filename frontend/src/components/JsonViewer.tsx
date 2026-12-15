import { ChevronRight, CircleCheck, Copy, Download } from 'lucide-react'
import { useState } from 'react'
import type { JsonValue } from '../lib/api'

function Node({ name, value, depth, last }: { name?: string; value: JsonValue; depth: number; last: boolean }) {
  const [open, setOpen] = useState(depth < 2)
  const isArray = Array.isArray(value)
  const isObject = value !== null && typeof value === 'object'
  const comma = last ? '' : ','
  const key =
    name !== undefined ? (
      <>
        <span className="text-[#7a62d6]">"{name}"</span>
        <span className="text-muted">: </span>
      </>
    ) : null

  if (!isObject) {
    let cls = 'text-[#2f9c7e]'
    let text = JSON.stringify(value)
    if (typeof value === 'number') cls = 'text-[#3f6fd1]'
    else if (typeof value === 'boolean') cls = 'text-[#d9583a]'
    else if (value === null) {
      cls = 'text-muted italic'
      text = 'null'
    }
    return (
      <div className="pl-5">
        {key}
        <span className={`break-all ${cls}`}>{text}</span>
        <span className="text-muted">{comma}</span>
      </div>
    )
  }

  const entries: [string | undefined, JsonValue][] = isArray
    ? (value as JsonValue[]).map((v) => [undefined, v])
    : Object.entries(value as Record<string, JsonValue>)
  const [openB, closeB] = isArray ? ['[', ']'] : ['{', '}']

  if (entries.length === 0) {
    return (
      <div className="pl-5">
        {key}
        <span className="text-muted">
          {openB}
          {closeB}
          {comma}
        </span>
      </div>
    )
  }

  return (
    <div className={depth === 0 ? '' : 'pl-5'}>
      <button type="button" onClick={() => setOpen((o) => !o)} className="group -ml-5 inline-flex items-center text-left" aria-expanded={open}>
        <ChevronRight className={`mr-1 h-4 w-4 text-muted transition-transform group-hover:text-primary ${open ? 'rotate-90' : ''}`} />
        {key}
        <span className="text-muted">{openB}</span>
        {!open && (
          <span className="mx-1 rounded-md bg-primary-soft px-1.5 text-[11px] font-semibold text-primary-dark">
            {entries.length} {isArray ? 'items' : 'keys'}
          </span>
        )}
        {!open && (
          <span className="text-muted">
            {closeB}
            {comma}
          </span>
        )}
      </button>
      {open && (
        <>
          <div className="border-l border-dashed border-line">
            {entries.map(([k, v], i) => (
              <Node key={k ?? i} name={k} value={v} depth={depth + 1} last={i === entries.length - 1} />
            ))}
          </div>
          <span className="text-muted">
            {closeB}
            {comma}
          </span>
        </>
      )}
    </div>
  )
}

export default function JsonViewer({ value, onDownload }: { value: JsonValue; onDownload?: () => void }) {
  const [copied, setCopied] = useState(false)
  const [treeKey, setTreeKey] = useState(0)

  async function copy() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(value, null, 2))
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-[#fcfcfa]">
      <div className="flex flex-wrap items-center gap-2 border-b border-line bg-white px-4 py-2.5">
        <span className="flex gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-coral" />
          <span className="h-2.5 w-2.5 rounded-full bg-lavender" />
          <span className="h-2.5 w-2.5 rounded-full bg-mint" />
        </span>
        <span className="ml-2 text-xs font-semibold text-muted">normalized.json</span>
        <div className="ml-auto flex gap-1.5">
          <button type="button" onClick={() => setTreeKey((k) => k + 1)} className="rounded-full px-3 py-1 text-xs font-semibold text-muted hover:bg-canvas hover:text-ink">
            Reset view
          </button>
          <button type="button" onClick={copy} className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold text-muted hover:bg-canvas hover:text-ink">
            {copied ? <CircleCheck className="h-3.5 w-3.5 text-mint-dark" /> : <Copy className="h-3.5 w-3.5" />}
            {copied ? 'Copied' : 'Copy'}
          </button>
          {onDownload && (
            <button type="button" onClick={onDownload} className="inline-flex items-center gap-1.5 rounded-full bg-primary-soft px-3 py-1 text-xs font-semibold text-primary-dark hover:bg-[#dde8fd]">
              <Download className="h-3.5 w-3.5" /> Download
            </button>
          )}
        </div>
      </div>
      <div className="max-h-[480px] overflow-auto p-4 pl-8 font-mono text-[12.5px] leading-6">
        <Node key={treeKey} value={value} depth={0} last />
      </div>
    </div>
  )
}
