import { AnimatePresence, motion } from 'framer-motion'
import { ArrowLeft, CloudUpload, History, LayoutDashboard, Menu, RefreshCw, TriangleAlert, X, type LucideIcon } from 'lucide-react'
import { useState } from 'react'
import { ConnectionNotice, Logo } from '../components/ui'
import UploadPanel from '../components/UploadPanel'
import { navigate, type Route } from '../lib/router'
import { useInvoiceStore } from '../lib/store'
import InvoiceList from './InvoiceList'
import Overview from './Overview'

type View = Extract<Route, { page: 'app' }>['view']

const NAV: { view: View; label: string; icon: LucideIcon; path: string }[] = [
  { view: 'overview', label: 'Overview', icon: LayoutDashboard, path: '/app' },
  { view: 'upload', label: 'Upload', icon: CloudUpload, path: '/app/upload' },
  { view: 'invoices', label: 'Invoice History', icon: History, path: '/app/invoices' },
  { view: 'failed', label: 'Failed Invoices', icon: TriangleAlert, path: '/app/failed' },
]

const TITLES: Record<View, { title: string; text: string }> = {
  overview: { title: 'Overview', text: 'Live statistics from the processing pipeline.' },
  upload: { title: 'Upload invoices', text: 'Send PDF invoices, invoice images or camera scans to the pipeline.' },
  invoices: { title: 'Invoice History', text: 'Every invoice processed through this workspace.' },
  failed: { title: 'Failed Invoices', text: 'Documents the pipeline could not process, with the actual errors.' },
}

function ModelStatus() {
  const { health, connectionError } = useInvoiceStore()
  let dot = 'bg-muted'
  let label = 'Checking…'
  let title = ''
  if (connectionError) {
    dot = 'bg-coral'
    label = 'API offline'
  } else if (health) {
    if (health.llm.reachable && health.llm.model_loaded !== false) {
      dot = 'bg-mint'
      label = `${health.llm.label} ready`
    } else if (health.llm.reachable && health.llm.local) {
      dot = 'bg-[#f6c453]'
      label = 'Model not loaded'
      title = `Configured model "${health.llm.model}" is not in LM Studio's loaded models.`
    } else {
      dot = 'bg-coral'
      label = `${health.llm.label} offline`
      title = health.llm.error ?? `Cannot reach ${health.llm.url}.`
    }
  }
  return (
    <span title={title} className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1.5 text-xs font-semibold text-ink">
      <span className={`relative h-2 w-2 rounded-full ${dot}`}>
        {dot === 'bg-mint' && <span className="absolute inset-0 animate-ping rounded-full bg-mint" />}
      </span>
      {label}
    </span>
  )
}

function Sidebar({ view, onNavigate }: { view: View; onNavigate?: () => void }) {
  const { stats, health } = useInvoiceStore()
  return (
    <div className="flex h-full flex-col">
      <button type="button" onClick={() => navigate('/')} className="px-2 py-1" aria-label="Back to InvoiceAI website">
        <Logo />
      </button>
      <nav className="mt-8 space-y-1">
        {NAV.map((n) => {
          const active = view === n.view
          const count = n.view === 'failed' ? stats?.failed : n.view === 'invoices' ? stats?.total : undefined
          return (
            <button
              key={n.view}
              type="button"
              onClick={() => {
                navigate(n.path)
                onNavigate?.()
              }}
              className={`relative flex w-full items-center gap-3 rounded-2xl px-3.5 py-2.5 text-sm font-semibold transition ${
                active ? 'text-primary-dark' : 'text-muted hover:bg-canvas hover:text-ink'
              }`}
            >
              {active && <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-2xl bg-primary-soft" transition={{ type: 'spring', stiffness: 400, damping: 34 }} />}
              <n.icon className="relative h-[18px] w-[18px]" />
              <span className="relative">{n.label}</span>
              {!!count && (
                <span
                  className={`relative ml-auto rounded-full px-2 py-0.5 text-[11px] ${n.view === 'failed' ? 'bg-coral-soft text-coral-dark' : 'bg-white text-muted ring-1 ring-line'}`}
                >
                  {count}
                </span>
              )}
            </button>
          )
        })}
      </nav>
      <div className="mt-auto space-y-3">
        <div className="rounded-2xl bg-gradient-to-br from-primary-soft via-lavender-soft to-mint-soft p-4">
          <p className="text-sm font-bold">{!health ? 'Where invoices are read' : health.llm.local ? 'Runs on this computer' : 'Uses cloud AI models'}</p>
          <p className="mt-1 text-xs leading-relaxed text-muted">
            {!health
              ? 'Shown once the API is connected.'
              : health.llm.local
                ? `Invoices are read by ${health.llm.model} in LM Studio. Their text stays here.`
                : 'Invoice text is sent to outside AI providers through FreeLLMAPI. Do not upload confidential invoices.'}
          </p>
        </div>
        <button type="button" onClick={() => navigate('/')} className="btn-ghost w-full">
          <ArrowLeft className="h-4 w-4" /> Back to website
        </button>
      </div>
    </div>
  )
}

export default function DashboardLayout({ route }: { route: Extract<Route, { page: 'app' }> }) {
  const { refresh, connectionError, lastUpdated } = useInvoiceStore()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [spinning, setSpinning] = useState(false)
  const t = TITLES[route.view]

  async function doRefresh() {
    setSpinning(true)
    await refresh()
    setTimeout(() => setSpinning(false), 400)
  }

  return (
    <div className="min-h-screen bg-canvas">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-line bg-white p-5 lg:block">
        <Sidebar view={route.view} />
      </aside>

      <AnimatePresence>
        {mobileOpen && (
          <>
            <motion.div className="fixed inset-0 z-40 bg-ink/20 backdrop-blur-sm lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setMobileOpen(false)} />
            <motion.aside
              className="fixed inset-y-0 left-0 z-50 w-72 border-r border-line bg-white p-5 lg:hidden"
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'spring', stiffness: 360, damping: 36 }}
            >
              <button type="button" className="absolute right-4 top-5 grid h-9 w-9 place-items-center rounded-full hover:bg-canvas" onClick={() => setMobileOpen(false)} aria-label="Close menu">
                <X className="h-5 w-5" />
              </button>
              <Sidebar view={route.view} onNavigate={() => setMobileOpen(false)} />
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 border-b border-line bg-canvas/85 backdrop-blur-xl">
          <div className="flex items-center gap-3 px-4 py-3 sm:px-8">
            <button type="button" className="grid h-10 w-10 place-items-center rounded-full border border-line bg-white lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu">
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-lg font-extrabold sm:text-xl">{t.title}</h1>
              <p className="hidden truncate text-xs text-muted sm:block">{t.text}</p>
            </div>
            <div className="ml-auto flex items-center gap-2">
              <span className="hidden md:inline-flex">
                <ModelStatus />
              </span>
              <button type="button" onClick={doRefresh} className="btn-ghost px-3.5 py-2" title={lastUpdated ? `Last updated ${lastUpdated.toLocaleTimeString()}` : undefined}>
                <RefreshCw className={`h-4 w-4 ${spinning ? 'animate-spin' : ''}`} />
                <span className="hidden sm:inline">Refresh</span>
              </button>
              <button type="button" onClick={() => navigate('/app/upload')} className="btn-primary px-4 py-2">
                <CloudUpload className="h-4 w-4" />
                <span className="hidden sm:inline">Upload</span>
              </button>
            </div>
          </div>
        </header>

        <main className="px-4 py-6 sm:px-8 sm:py-8">
          {connectionError && route.view !== 'upload' && (
            <div className="mb-6">
              <ConnectionNotice message={connectionError} />
            </div>
          )}
          <AnimatePresence mode="wait">
            <motion.div key={route.view} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.22 }}>
              {route.view === 'overview' && <Overview />}
              {route.view === 'upload' && (
                <div className="mx-auto max-w-2xl">
                  <div className="card p-5 sm:p-8">
                    <UploadPanel variant="dashboard" />
                  </div>
                </div>
              )}
              {route.view === 'invoices' && <InvoiceList mode="all" selectedId={route.invoiceId} />}
              {route.view === 'failed' && <InvoiceList mode="failed" selectedId={route.invoiceId} />}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
    </div>
  )
}
