import { AnimatePresence, motion } from 'framer-motion'
import { LayoutDashboard, Menu, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Logo } from '../components/ui'
import { navigate, scrollToSection } from '../lib/router'

const LINKS = [
  { id: 'home', label: 'Home' },
  { id: 'about', label: 'About' },
  { id: 'workflow', label: 'Workflow' },
  { id: 'technology', label: 'Technology' },
]

export default function Navbar() {
  const [scrolled, setScrolled] = useState(false)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  const go = (id: string) => {
    setOpen(false)
    scrollToSection(id)
  }

  return (
    <header className="fixed inset-x-0 top-0 z-50 px-3 pt-3 sm:px-6">
      <nav
        className={`mx-auto flex max-w-6xl items-center gap-4 rounded-full px-4 py-2.5 transition-all duration-300 sm:px-5 ${
          scrolled ? 'border border-line bg-white/85 shadow-[var(--shadow-soft)] backdrop-blur-xl' : 'border border-transparent'
        }`}
      >
        <button type="button" onClick={() => go('home')} aria-label="InvoiceAI home">
          <Logo />
        </button>
        <ul className="ml-6 hidden items-center gap-1 md:flex">
          {LINKS.map((l) => (
            <li key={l.id}>
              <button type="button" onClick={() => go(l.id)} className="rounded-full px-3.5 py-2 text-sm font-medium text-muted transition hover:bg-primary-soft/60 hover:text-ink">
                {l.label}
              </button>
            </li>
          ))}
        </ul>
        <div className="ml-auto hidden items-center gap-2 md:flex">
          <button type="button" className="btn-ghost" onClick={() => navigate('/app')}>
            <LayoutDashboard className="h-4 w-4" /> Dashboard
          </button>
          <button type="button" className="btn-primary" onClick={() => go('try')}>
            Try InvoiceAI
          </button>
        </div>
        <button
          type="button"
          className="ml-auto grid h-10 w-10 place-items-center rounded-full border border-line bg-white md:hidden"
          onClick={() => setOpen((o) => !o)}
          aria-label={open ? 'Close menu' : 'Open menu'}
          aria-expanded={open}
        >
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </nav>
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            className="card mx-auto mt-2 max-w-6xl p-3 md:hidden"
          >
            {LINKS.map((l) => (
              <button key={l.id} type="button" onClick={() => go(l.id)} className="block w-full rounded-2xl px-4 py-3 text-left font-medium hover:bg-canvas">
                {l.label}
              </button>
            ))}
            <div className="mt-2 grid grid-cols-2 gap-2">
              <button type="button" className="btn-ghost" onClick={() => navigate('/app')}>
                Dashboard
              </button>
              <button type="button" className="btn-primary" onClick={() => go('try')}>
                Try InvoiceAI
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  )
}
