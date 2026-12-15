import { motion } from 'framer-motion'
import { ArrowRight, CircleCheck, CloudUpload, FileText, Inbox, LoaderCircle, TriangleAlert, type LucideIcon } from 'lucide-react'
import { EmptyState, StatusBadge } from '../components/ui'
import { formatDate } from '../lib/format'
import { navigate } from '../lib/router'
import { useInvoiceStore } from '../lib/store'

function StatCard({ label, value, icon: Icon, tint, delay, hint }: { label: string; value: number | null; icon: LucideIcon; tint: string; delay: number; hint: string }) {
  return (
    <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay, duration: 0.4 }} whileHover={{ y: -3 }} className="card relative overflow-hidden p-5">
      <div className={`absolute -right-6 -top-6 h-24 w-24 rounded-full opacity-60 blur-2xl ${tint.split(' ')[0]}`} />
      <div className="relative flex items-center justify-between">
        <p className="text-sm font-semibold text-muted">{label}</p>
        <span className={`grid h-10 w-10 place-items-center rounded-2xl ${tint}`}>
          <Icon className={`h-5 w-5 ${label === 'Currently processing' && value ? 'animate-spin' : ''}`} />
        </span>
      </div>
      <p className="relative mt-4 font-display text-4xl font-extrabold">{value ?? '—'}</p>
      <p className="relative mt-1 text-xs text-muted">{hint}</p>
    </motion.div>
  )
}

export default function Overview() {
  const { stats, invoices, loading, health } = useInvoiceStore()
  const recent = invoices.slice(0, 6)
  const processing = (stats?.processing ?? 0) + (stats?.queued ?? 0)

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Total invoices" value={stats?.total ?? null} icon={FileText} tint="bg-primary-soft text-primary" delay={0} hint="Uploaded to this workspace" />
        <StatCard label="Successfully processed" value={stats?.success ?? null} icon={CircleCheck} tint="bg-mint-soft text-mint-dark" delay={0.05} hint="Excel file generated" />
        <StatCard label="Failed invoices" value={stats?.failed ?? null} icon={TriangleAlert} tint="bg-coral-soft text-coral-dark" delay={0.1} hint="See Failed Invoices for errors" />
        <StatCard
          label="Currently processing"
          value={stats ? processing : null}
          icon={LoaderCircle}
          tint="bg-lavender-soft text-lavender-dark"
          delay={0.15}
          hint={stats?.queued ? `${stats.processing} running · ${stats.queued} queued` : 'Running or waiting in queue'}
        />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <section className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-line px-5 py-4">
            <h2 className="font-bold">Recent invoices</h2>
            {invoices.length > 0 && (
              <button type="button" className="inline-flex items-center gap-1 text-sm font-semibold text-primary hover:text-primary-dark" onClick={() => navigate('/app/invoices')}>
                View all <ArrowRight className="h-4 w-4" />
              </button>
            )}
          </div>
          {loading ? (
            <div className="space-y-3 p-5">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-12 animate-pulse rounded-2xl bg-canvas" />
              ))}
            </div>
          ) : recent.length === 0 ? (
            <EmptyState
              icon={Inbox}
              title="No invoices yet"
              text="Upload your first invoice to get started. Your invoice history will appear here."
              action={
                <button type="button" className="btn-primary" onClick={() => navigate('/app/upload')}>
                  <CloudUpload className="h-4 w-4" /> Upload invoice
                </button>
              }
            />
          ) : (
            <ul className="divide-y divide-line">
              {recent.map((inv) => (
                <li key={inv.id}>
                  <button
                    type="button"
                    onClick={() => navigate(`/app/${inv.status === 'failed' ? 'failed' : 'invoices'}/${inv.id}`)}
                    className="flex w-full items-center gap-4 px-5 py-3.5 text-left transition hover:bg-canvas/70"
                  >
                    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-coral-soft text-[10px] font-extrabold text-coral-dark">PDF</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold">{inv.filename}</span>
                      <span className="block truncate text-xs text-muted">
                        {formatDate(inv.uploaded_at)}
                        {inv.status === 'processing' || inv.status === 'queued' ? ` · ${inv.stage}` : ''}
                      </span>
                    </span>
                    <StatusBadge status={inv.status} warnings={inv.warning_count} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card p-5">
          <h2 className="font-bold">System status</h2>
          <p className="mt-1 text-xs text-muted">Checked live from the API adapter.</p>
          <ul className="mt-5 space-y-3 text-sm">
            <StatusRow ok={!!health} label="API adapter" detail={health ? 'Connected' : 'Not reachable'} />
            <StatusRow
              ok={!!health?.llm.reachable}
              label={health?.llm.label ?? 'Model server'}
              detail={health ? (health.llm.reachable ? health.llm.url : `Offline (${health.llm.url || 'not configured'})`) : '—'}
            />
            <StatusRow
              ok={health ? health.llm.reachable && health.llm.model_loaded !== false : false}
              warn={health?.llm.reachable && health.llm.model_loaded === false}
              label="Model"
              detail={health ? `${health.llm.model || 'not configured'}${health.llm.model_loaded === false ? ' (not loaded)' : health.llm.model_loaded ? ' (loaded)' : ''}` : '—'}
            />
            <StatusRow ok={!!health?.pdftotext_found} label="pdftotext (Poppler)" detail={health ? (health.pdftotext_found ? 'Found in bin/' : 'Missing') : '—'} />
          </ul>
          {health && !health.llm.reachable && (
            <p className="mt-5 rounded-2xl bg-coral-soft/70 p-3 text-xs leading-relaxed text-ink">
              {health.llm.local ? (
                <>
                  Open LM Studio, load <strong>{health.llm.model}</strong> and start the Local Server.
                </>
              ) : (
                <>{health.llm.error ?? 'The model server did not answer.'} Start FreeLLMAPI and check the .env file.</>
              )}{' '}
              Uploads will fail until it is running.
            </p>
          )}
          {health?.llm.local && health.llm.reachable && health.llm.model_loaded === false && (
            <p className="mt-5 rounded-2xl bg-[#fff9ec] p-3 text-xs leading-relaxed text-ink">
              <strong>{health.llm.model}</strong> is not loaded. LM Studio tries to load it on the first request, which can fail when memory is low. To load it
              manually (CPU only, smaller context):
              <code className="mt-2 block break-all rounded-lg bg-white px-2 py-1 font-mono ring-1 ring-line">
                lms load {health.llm.model} --context-length 4096 --gpu off
              </code>
            </p>
          )}
        </section>
      </div>
    </div>
  )
}

function StatusRow({ ok, warn, label, detail }: { ok: boolean; warn?: boolean; label: string; detail: string }) {
  return (
    <li className="flex items-center gap-3 rounded-2xl bg-canvas/70 px-3.5 py-3">
      <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${ok ? 'bg-mint' : warn ? 'bg-[#f6c453]' : 'bg-coral'}`} />
      <span className="font-semibold">{label}</span>
      <span className="ml-auto truncate text-xs text-muted">{detail}</span>
    </li>
  )
}
