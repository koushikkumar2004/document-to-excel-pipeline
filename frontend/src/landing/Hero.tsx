import { motion } from 'framer-motion'
import { ArrowRight, Braces, Cpu, FileSpreadsheet, ShieldCheck, Sparkles } from 'lucide-react'
import { scrollToSection } from '../lib/router'

const ease = [0.22, 1, 0.36, 1] as const

function Float({ children, className, delay = 0 }: { children: React.ReactNode; className: string; delay?: number }) {
  return (
    <motion.div
      className={`absolute ${className}`}
      initial={{ opacity: 0, scale: 0.8 }}
      animate={{ opacity: 1, scale: 1, y: [0, -10, 0] }}
      transition={{
        opacity: { duration: 0.6, delay: 0.6 + delay },
        scale: { duration: 0.6, delay: 0.6 + delay, ease },
        y: { duration: 5 + delay * 2, repeat: Infinity, ease: 'easeInOut', delay: 1 + delay },
      }}
    >
      {children}
    </motion.div>
  )
}

function Chip({ label, icon, cls }: { label: string; icon: React.ReactNode; cls: string }) {
  return (
    <div className="flex items-center gap-2 rounded-2xl border border-white/80 bg-white/90 px-3 py-2 shadow-[var(--shadow-lift)] backdrop-blur">
      <span className={`grid h-8 w-8 place-items-center rounded-xl ${cls}`}>{icon}</span>
      <span className="text-sm font-bold">{label}</span>
    </div>
  )
}

function InvoiceIllustration() {
  return (
    <div className="relative mx-auto aspect-[5/5] w-full max-w-[520px]">
      {/* soft blobs */}
      <div className="absolute left-[8%] top-[6%] h-64 w-64 rounded-full bg-lavender/40 blur-3xl" />
      <div className="absolute bottom-[4%] right-[4%] h-64 w-64 rounded-full bg-mint/40 blur-3xl" />

      {/* invoice paper */}
      <motion.div
        initial={{ opacity: 0, y: 30, rotate: -4 }}
        animate={{ opacity: 1, y: 0, rotate: -4 }}
        transition={{ duration: 0.9, delay: 0.25, ease }}
        className="absolute left-[6%] top-[10%] w-[58%] rounded-3xl border border-line bg-white p-5 shadow-[var(--shadow-lift)]"
      >
        <div className="flex items-center justify-between">
          <div className="h-3 w-20 rounded-full bg-ink/80" />
          <span className="rounded-md bg-coral-soft px-2 py-0.5 text-[10px] font-extrabold text-coral-dark">INVOICE</span>
        </div>
        <div className="mt-4 space-y-1.5">
          <div className="h-2 w-28 rounded-full bg-line" />
          <div className="h-2 w-20 rounded-full bg-line" />
        </div>
        <div className="mt-5 space-y-2.5">
          {[70, 55, 80, 45].map((w, i) => (
            <div key={i} className="flex items-center gap-2">
              <div className="h-2 rounded-full bg-[#e9edf3]" style={{ width: `${w}%` }} />
              <div className="ml-auto h-2 w-8 rounded-full bg-[#e9edf3]" />
            </div>
          ))}
        </div>
        <div className="mt-5 flex items-center justify-between border-t border-dashed border-line pt-3">
          <div className="h-2.5 w-12 rounded-full bg-line" />
          <div className="h-3 w-16 rounded-full bg-primary/70" />
        </div>
        {/* scanning beam */}
        <motion.div
          className="pointer-events-none absolute inset-x-3 h-10 rounded-xl bg-gradient-to-b from-transparent via-primary/15 to-transparent"
          initial={{ top: '8%' }}
          animate={{ top: ['8%', '80%', '8%'] }}
          transition={{ duration: 4, repeat: Infinity, ease: 'easeInOut', delay: 1.2 }}
        />
      </motion.div>

      {/* spreadsheet output */}
      <motion.div
        initial={{ opacity: 0, y: 30, rotate: 3 }}
        animate={{ opacity: 1, y: 0, rotate: 3 }}
        transition={{ duration: 0.9, delay: 0.45, ease }}
        className="absolute bottom-[8%] right-[4%] w-[58%] overflow-hidden rounded-3xl border border-line bg-white shadow-[var(--shadow-lift)]"
      >
        <div className="flex items-center gap-2 border-b border-line bg-mint-soft px-4 py-2.5">
          <FileSpreadsheet className="h-4 w-4 text-mint-dark" />
          <span className="text-xs font-bold text-mint-dark">invoice.xlsx</span>
        </div>
        <div className="grid grid-cols-3 text-[10px]">
          {['document_number', 'seller_name', 'total_amount'].map((h) => (
            <div key={h} className="truncate border-b border-r border-line bg-canvas px-2 py-1.5 font-mono font-semibold text-muted">
              {h}
            </div>
          ))}
          {Array.from({ length: 9 }).map((_, i) => (
            <div key={i} className="border-b border-r border-line px-2 py-2">
              <motion.div
                className={`h-1.5 rounded-full ${i % 3 === 2 ? 'bg-primary/50' : 'bg-[#e3e7ee]'}`}
                initial={{ width: 0 }}
                animate={{ width: `${55 + ((i * 17) % 40)}%` }}
                transition={{ duration: 0.6, delay: 1.2 + i * 0.08 }}
              />
            </div>
          ))}
        </div>
      </motion.div>

      {/* floating chips */}
      <Float className="right-[6%] top-[6%]" delay={0}>
        <Chip label="PDF" cls="bg-coral-soft text-coral-dark" icon={<span className="text-[10px] font-extrabold">PDF</span>} />
      </Float>
      <Float className="left-[40%] top-[44%]" delay={0.3}>
        <Chip label="AI reader" cls="bg-gradient-to-br from-primary to-lavender text-white" icon={<Cpu className="h-4 w-4" />} />
      </Float>
      <Float className="bottom-[2%] left-[4%]" delay={0.6}>
        <Chip label="JSON" cls="bg-lavender-soft text-lavender-dark" icon={<Braces className="h-4 w-4" />} />
      </Float>
      <Float className="right-[0%] top-[40%]" delay={0.9}>
        <Chip label="Excel" cls="bg-mint-soft text-mint-dark" icon={<FileSpreadsheet className="h-4 w-4" />} />
      </Float>
    </div>
  )
}

export default function Hero() {
  return (
    <section id="home" className="relative overflow-hidden pb-20 pt-32 sm:pt-36 lg:pb-28">
      <div className="pointer-events-none absolute inset-0 -z-10">
        <div className="absolute -top-40 left-1/2 h-[520px] w-[900px] -translate-x-1/2 rounded-full bg-gradient-to-r from-primary-soft via-lavender-soft to-mint-soft opacity-80 blur-3xl" />
        <div
          className="absolute inset-0 opacity-[0.35]"
          style={{ backgroundImage: 'radial-gradient(#dfe3ea 1px, transparent 1px)', backgroundSize: '28px 28px', maskImage: 'linear-gradient(to bottom, black, transparent 75%)' }}
        />
      </div>

      <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 sm:px-6 lg:grid-cols-[1.05fr_1fr]">
        <div className="text-center lg:text-left">
          <motion.span initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }} className="eyebrow">
            <Sparkles className="h-3.5 w-3.5 text-primary" /> Document automation
          </motion.span>
          <motion.h1
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.1, ease }}
            className="mt-6 text-[2.6rem] font-extrabold leading-[1.05] sm:text-6xl lg:text-[4.1rem]"
          >
            Turn Invoices Into{' '}
            <span className="font-serif font-semibold italic text-primary">Structured Data</span>{' '}
            <span className="relative whitespace-nowrap">
              With AI.
              <svg className="absolute -bottom-2 left-0 w-full" viewBox="0 0 200 12" preserveAspectRatio="none" aria-hidden>
                <motion.path
                  d="M2 9 C 60 2, 140 2, 198 8"
                  fill="none"
                  stroke="#8BDCC5"
                  strokeWidth="5"
                  strokeLinecap="round"
                  initial={{ pathLength: 0 }}
                  animate={{ pathLength: 1 }}
                  transition={{ duration: 0.9, delay: 0.8 }}
                />
              </svg>
            </span>
          </motion.h1>
          <motion.p
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.2, ease }}
            className="mx-auto mt-7 max-w-xl text-lg leading-relaxed text-muted lg:mx-0"
          >
            An intelligent document automation system that extracts invoice information, organizes it into structured JSON and generates Excel files using AI language models.
          </motion.p>
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.3, ease }}
            className="mt-9 flex flex-col justify-center gap-3 sm:flex-row lg:justify-start"
          >
            <button type="button" className="btn-primary px-7 py-3.5 text-base" onClick={() => scrollToSection('try')}>
              Try InvoiceAI <ArrowRight className="h-4 w-4" />
            </button>
            <button type="button" className="btn-ghost px-7 py-3.5 text-base" onClick={() => scrollToSection('workflow')}>
              Explore How It Works
            </button>
          </motion.div>
          <motion.ul
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.7, delay: 0.5 }}
            className="mt-9 flex flex-wrap justify-center gap-x-6 gap-y-2 text-sm text-muted lg:justify-start"
          >
            <li className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-mint-dark" /> Flags values to check
            </li>
            <li className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-primary" /> Cloud or local model
            </li>
            <li className="flex items-center gap-2">
              <FileSpreadsheet className="h-4 w-4 text-lavender-dark" /> Fixed Excel schema
            </li>
          </motion.ul>
        </div>
        <InvoiceIllustration />
      </div>
    </section>
  )
}
