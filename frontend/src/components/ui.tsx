import { motion } from 'framer-motion'
import { CircleCheck, Clock, LoaderCircle, Plug, TriangleAlert, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import type { InvoiceStatus } from '../lib/api'

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <span className="relative grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-primary to-lavender shadow-[0_6px_16px_-6px_rgb(91_141_239/0.8)]">
        <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden>
          <path d="M7 3.5h6.5l4 4V19a1.5 1.5 0 0 1-1.5 1.5H7A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5Z" fill="#fff" />
          <path d="M8.5 12h6M8.5 15h4" stroke="#5B8DEF" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
        <span className="absolute -right-0.5 -top-0.5 h-3 w-3 rounded-full border-2 border-white bg-mint" />
      </span>
      {!compact && (
        <span className="font-display text-lg font-extrabold tracking-tight text-ink">
          Invoice<span className="text-primary">AI</span>
        </span>
      )}
    </span>
  )
}

const STATUS: Record<InvoiceStatus, { label: string; cls: string; icon: LucideIcon; spin?: boolean }> = {
  success: { label: 'Success', cls: 'bg-mint-soft text-mint-dark ring-mint/50', icon: CircleCheck },
  processing: { label: 'Processing', cls: 'bg-primary-soft text-primary-dark ring-primary/30', icon: LoaderCircle, spin: true },
  queued: { label: 'Queued', cls: 'bg-lavender-soft text-lavender-dark ring-lavender/50', icon: Clock },
  failed: { label: 'Failed', cls: 'bg-coral-soft text-coral-dark ring-coral/50', icon: TriangleAlert },
}

export function StatusBadge({ status, warnings }: { status: InvoiceStatus; warnings?: number | null }) {
  const s = STATUS[status] ?? STATUS.queued
  const Icon = s.icon
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ${s.cls}`}>
        <Icon className={`h-3.5 w-3.5 ${s.spin ? 'animate-spin' : ''}`} />
        {s.label}
      </span>
      {status === 'success' && !!warnings && (
        <span
          className="inline-flex items-center rounded-full bg-[#fff7e6] px-2 py-1 text-[11px] font-semibold text-[#b7791f] ring-1 ring-[#f6d58e]"
          title="The pipeline logged warnings for this document. Review the extracted values."
        >
          {warnings} warning{warnings === 1 ? '' : 's'}
        </span>
      )}
    </span>
  )
}

export function EmptyState({ icon: Icon, title, text, action }: { icon: LucideIcon; title: string; text: string; action?: ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className="flex flex-col items-center px-6 py-14 text-center"
    >
      <div className="relative mb-5">
        <div className="absolute inset-0 -z-10 scale-150 rounded-full bg-gradient-to-br from-primary-soft via-lavender-soft to-mint-soft blur-xl" />
        <div className="grid h-16 w-16 place-items-center rounded-2xl border border-line bg-white shadow-[var(--shadow-soft)]">
          <Icon className="h-7 w-7 text-primary" />
        </div>
      </div>
      <h3 className="text-lg font-bold">{title}</h3>
      <p className="mt-1.5 max-w-sm text-sm text-muted">{text}</p>
      {action && <div className="mt-5">{action}</div>}
    </motion.div>
  )
}

export function ConnectionNotice({ message, compact = false }: { message: string; compact?: boolean }) {
  return (
    <div className="rounded-2xl border border-coral/40 bg-coral-soft/70 p-4 text-sm text-ink">
      <div className="flex items-start gap-3">
        <Plug className="mt-0.5 h-5 w-5 shrink-0 text-coral-dark" />
        <div>
          <p className="font-semibold text-coral-dark">{message}</p>
          {!compact && (
            <>
              <p className="mt-1 text-muted">Start the API adapter from the project folder, then this page reconnects automatically:</p>
              <code className="mt-2 inline-block rounded-lg bg-white px-2.5 py-1 font-mono text-xs text-ink ring-1 ring-line">
                python webapp\api_server.py
              </code>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export function Reveal({ children, delay = 0, className = '' }: { children: ReactNode; delay?: number; className?: string }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-80px' }}
      transition={{ duration: 0.6, delay, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  )
}

export function SectionHeading({ eyebrow, title, text, center = true }: { eyebrow: string; title: ReactNode; text?: string; center?: boolean }) {
  return (
    <Reveal className={center ? 'mx-auto max-w-2xl text-center' : 'max-w-2xl'}>
      <span className="eyebrow">{eyebrow}</span>
      <h2 className="mt-4 text-3xl font-extrabold leading-tight sm:text-4xl md:text-[2.75rem]">{title}</h2>
      {text && <p className="mt-4 text-base leading-relaxed text-muted sm:text-lg">{text}</p>}
    </Reveal>
  )
}

/** Small square showing what was uploaded. `className` sets its size. */
export function FileBadge({ kind, className = 'h-10 w-10 rounded-xl text-[10px]' }: { kind: 'pdf' | 'image'; className?: string }) {
  const tint = kind === 'image' ? 'bg-lavender-soft text-primary' : 'bg-coral-soft text-coral-dark'
  return <span className={`grid shrink-0 place-items-center font-extrabold ${tint} ${className}`}>{kind === 'image' ? 'IMG' : 'PDF'}</span>
}
