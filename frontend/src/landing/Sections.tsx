import { motion } from 'framer-motion'
import {
  ArrowRight,
  Bot,
  Braces,
  Clock,
  CloudUpload,
  Code2,
  Cpu,
  Download,
  FileSpreadsheet,
  FileText,
  LayoutDashboard,
  ScanText,
  Server,
  ShieldCheck,
  Table2,
  Wand2,
  type LucideIcon,
} from 'lucide-react'
import UploadPanel from '../components/UploadPanel'
import { Logo, Reveal, SectionHeading } from '../components/ui'
import { navigate, scrollToSection } from '../lib/router'

/* ---------------------------------------------------------------- About */

const ABOUT_CARDS: { icon: LucideIcon; title: string; text: string; tint: string }[] = [
  {
    icon: ScanText,
    title: 'Intelligent Extraction',
    text: 'Text is pulled from the PDF, or read from an image with OCR, and interpreted by a language model that understands invoices in many different layouts — no templates per vendor.',
    tint: 'from-primary-soft to-white text-primary',
  },
  {
    icon: Braces,
    title: 'Structured Data',
    text: 'Every invoice is mapped to the same fixed schema: 17 header fields, 6 line-item fields and overflow columns, validated and retried when the output is wrong.',
    tint: 'from-lavender-soft to-white text-lavender-dark',
  },
  {
    icon: FileSpreadsheet,
    title: 'Automated Excel Generation',
    text: 'Numbers and dates are normalised and written to a ready-to-use .xlsx file, plus a diagnostic report that flags anything worth reviewing.',
    tint: 'from-mint-soft to-white text-mint-dark',
  },
]

export function About() {
  return (
    <section id="about" className="scroll-mt-24 py-20 sm:py-28">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <div className="grid items-end gap-10 lg:grid-cols-2">
          <SectionHeading
            center={false}
            eyebrow="About InvoiceAI"
            title={
              <>
                From Unstructured Documents to <span className="font-serif font-semibold italic text-primary">Organized</span> Data.
              </>
            }
          />
          <Reveal delay={0.1}>
            <p className="text-lg leading-relaxed text-muted">
              Typing invoice details into spreadsheets by hand is slow and error-prone, and every supplier lays out their invoices differently. InvoiceAI automates the
              reading, extraction and structuring — and turns the result into Excel files your team can use straight away.
            </p>
          </Reveal>
        </div>
        <div className="mt-14 grid gap-5 md:grid-cols-3">
          {ABOUT_CARDS.map((c, i) => (
            <Reveal key={c.title} delay={i * 0.08}>
              <motion.article whileHover={{ y: -6 }} transition={{ type: 'spring', stiffness: 300, damping: 24 }} className="card h-full p-7">
                <div className={`grid h-12 w-12 place-items-center rounded-2xl bg-gradient-to-br ${c.tint}`}>
                  <c.icon className="h-6 w-6" />
                </div>
                <h3 className="mt-6 text-xl font-bold">{c.title}</h3>
                <p className="mt-3 leading-relaxed text-muted">{c.text}</p>
              </motion.article>
            </Reveal>
          ))}
        </div>
        <Reveal delay={0.1}>
          <div className="mt-5 grid gap-5 rounded-3xl bg-gradient-to-r from-primary-soft via-lavender-soft to-mint-soft p-[1px] sm:grid-cols-1">
            <div className="flex flex-col items-start gap-4 rounded-[calc(1.5rem-1px)] bg-white/90 p-6 sm:flex-row sm:items-center">
              <Clock className="h-6 w-6 shrink-0 text-primary" />
              <p className="text-muted">
                <span className="font-semibold text-ink">Manual entry vs. InvoiceAI:</span> instead of copying fields line by line, drop in a PDF or a photo and review the structured
                result. Everything runs on your own computer, so invoice contents never leave it.
              </p>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------ Technology */

// Only technologies actually used by this repository (see requirements.txt, config.ini, bin/, frontend/package.json).
const TECH: { icon: LucideIcon; name: string; role: string; text: string; tint: string }[] = [
  { icon: Code2, name: 'Python', role: 'Pipeline', text: 'pipeline.py orchestrates extraction, batching, validation, retries and Excel writing.', tint: 'bg-primary-soft text-primary' },
  { icon: Bot, name: 'FreeLLMAPI', role: 'Model router', text: 'Forwards the invoice text to free cloud models, which return structured JSON. Use it only for invoices you may share.', tint: 'bg-lavender-soft text-lavender-dark' },
  { icon: Cpu, name: 'LM Studio', role: 'Local alternative', text: 'Runs Qwen 2.5 on this computer instead: slower, but the invoice text never leaves it.', tint: 'bg-mint-soft text-mint-dark' },
  { icon: FileText, name: 'Poppler pdftotext', role: 'Text extraction', text: 'Bundled pdftotext.exe extracts clean, page-separated text from PDFs.', tint: 'bg-coral-soft text-coral-dark' },
  { icon: Table2, name: 'OpenPyXL', role: 'Excel output', text: 'Writes the final and raw .xlsx workbooks with typed numbers and dates.', tint: 'bg-mint-soft text-mint-dark' },
  { icon: Server, name: 'Requests', role: 'HTTP client', text: 'Sends prompts to the model server with a deadline, retries and error handling.', tint: 'bg-primary-soft text-primary' },
  { icon: Wand2, name: 'React + TypeScript + Vite', role: 'This web app', text: 'Typed, component-based frontend for uploads, history and results.', tint: 'bg-lavender-soft text-lavender-dark' },
  { icon: ShieldCheck, name: 'Tailwind CSS + Framer Motion', role: 'Design & motion', text: 'Utility-first styling and subtle, accessible animations.', tint: 'bg-coral-soft text-coral-dark' },
]

export function Technology() {
  return (
    <section id="technology" className="scroll-mt-24 bg-white py-20 sm:py-28">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <SectionHeading
          eyebrow="Technology"
          title={
            <>
              Built on an <span className="font-serif font-semibold italic text-primary">open</span> stack.
            </>
          }
          text="Every component runs on your own machine. These are the tools this project actually uses."
        />
        <div className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {TECH.map((t, i) => (
            <Reveal key={t.name} delay={(i % 4) * 0.06}>
              <motion.div whileHover={{ y: -4 }} className="h-full rounded-3xl border border-line bg-canvas/60 p-6 transition-colors hover:bg-white hover:shadow-[var(--shadow-soft)]">
                <div className="flex items-center gap-3">
                  <span className={`grid h-11 w-11 place-items-center rounded-2xl ${t.tint}`}>
                    <t.icon className="h-5 w-5" />
                  </span>
                  <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">{t.role}</span>
                </div>
                <h3 className="mt-5 text-base font-bold">{t.name}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted">{t.text}</p>
              </motion.div>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  )
}

/* -------------------------------------------------------------- Workflow */

const STEPS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: CloudUpload, title: 'Upload invoice', text: 'Drop a PDF, or scan an image.' },
  { icon: ScanText, title: 'Extract text', text: 'pdftotext for PDFs, OCR for images and scans.' },
  { icon: Bot, title: 'AI reads it', text: 'A language model finds the invoice facts.' },
  { icon: Braces, title: 'Structured JSON', text: 'Facts are returned as JSON records.' },
  { icon: ShieldCheck, title: 'Validate & normalise', text: 'Checked, retried, numbers and dates typed.' },
  { icon: FileSpreadsheet, title: 'Generate Excel', text: 'Mapped to a fixed .xlsx schema.' },
  { icon: Download, title: 'Download', text: 'Get the Excel and JSON output.' },
]

export function Workflow() {
  return (
    <section id="workflow" className="scroll-mt-24 py-20 sm:py-28">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <SectionHeading
          eyebrow="How it works"
          title={
            <>
              Seven steps from <span className="font-serif font-semibold italic text-primary">PDF</span> to spreadsheet.
            </>
          }
          text="No templates and no manual typing. Here is what happens after you upload an invoice."
        />

        <div className="relative mt-16">
          {/* desktop connector line */}
          <div className="absolute left-[7%] right-[7%] top-8 hidden h-[3px] overflow-hidden rounded-full bg-line lg:block">
            <motion.div
              className="h-full origin-left rounded-full bg-gradient-to-r from-primary via-lavender to-mint"
              initial={{ scaleX: 0 }}
              whileInView={{ scaleX: 1 }}
              viewport={{ once: true, margin: '-120px' }}
              transition={{ duration: 1.8, ease: 'easeInOut' }}
            />
            <motion.div
              className="absolute top-1/2 h-2.5 w-2.5 -translate-y-1/2 rounded-full bg-white shadow-[0_0_0_3px_#5B8DEF]"
              animate={{ left: ['0%', '100%'] }}
              transition={{ duration: 5, repeat: Infinity, ease: 'easeInOut', delay: 2 }}
            />
          </div>
          {/* mobile connector line */}
          <div className="absolute bottom-8 left-8 top-8 w-[3px] rounded-full bg-gradient-to-b from-primary via-lavender to-mint lg:hidden" />

          <ol className="relative grid gap-6 lg:grid-cols-7 lg:gap-3">
            {STEPS.map((s, i) => (
              <motion.li
                key={s.title}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, margin: '-80px' }}
                transition={{ duration: 0.5, delay: i * 0.12 }}
                className="flex items-start gap-5 lg:flex-col lg:items-center lg:text-center"
              >
                <div className="relative grid h-16 w-16 shrink-0 place-items-center rounded-2xl border border-line bg-white shadow-[var(--shadow-soft)]">
                  <s.icon className="h-7 w-7 text-primary" />
                  <span className="absolute -right-2 -top-2 grid h-6 w-6 place-items-center rounded-full bg-ink text-[11px] font-bold text-white">{i + 1}</span>
                </div>
                <div className="pt-2 lg:pt-4">
                  <h3 className="text-[15px] font-bold">{s.title}</h3>
                  <p className="mt-1 text-sm leading-snug text-muted">{s.text}</p>
                </div>
              </motion.li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------- Try */

export function TrySection() {
  return (
    <section id="try" className="scroll-mt-24 py-20 sm:py-28">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <div className="relative overflow-hidden rounded-[2rem] border border-line bg-white p-6 shadow-[var(--shadow-soft)] sm:p-10 lg:p-14">
          <div className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-lavender/30 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 -left-24 h-72 w-72 rounded-full bg-mint/30 blur-3xl" />
          <div className="relative grid gap-10 lg:grid-cols-[0.9fr_1.1fr]">
            <div>
              <span className="eyebrow">Try InvoiceAI</span>
              <h2 className="mt-4 text-3xl font-extrabold leading-tight sm:text-4xl">
                Ready to turn your invoices into <span className="font-serif font-semibold italic text-primary">structured data</span>?
              </h2>
              <p className="mt-4 leading-relaxed text-muted">
                Upload a PDF or an image and the real pipeline processes it. With FreeLLMAPI its text is sent to cloud providers, so use a sample or an invoice you may share. You will see each stage as it happens, then download the Excel file it generates.
              </p>
              <ul className="mt-6 space-y-3 text-sm text-muted">
                {['Requires the API adapter and a model server (FreeLLMAPI or LM Studio) to be running', 'PDFs, scanned PDFs and images (JPG, PNG, WebP, BMP, TIFF). Pictures are read on this computer.', 'Results also appear in the dashboard history'].map((t) => (
                  <li key={t} className="flex items-start gap-2.5">
                    <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-mint" /> {t}
                  </li>
                ))}
              </ul>
            </div>
            <UploadPanel variant="landing" />
          </div>
        </div>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------- Dashboard CTA */

export function DashboardCta() {
  return (
    <section className="pb-20 sm:pb-28">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <Reveal>
          <div className="relative overflow-hidden rounded-[2rem] bg-gradient-to-br from-primary via-[#7f9ff2] to-lavender p-8 text-white sm:p-12">
            <div
              className="absolute inset-0 opacity-20"
              style={{ backgroundImage: 'radial-gradient(#fff 1px, transparent 1px)', backgroundSize: '22px 22px' }}
            />
            <div className="relative flex flex-col items-start justify-between gap-8 md:flex-row md:items-center">
              <div className="max-w-xl">
                <h2 className="text-3xl font-extrabold leading-tight sm:text-4xl">
                  Manage every invoice in one <span className="font-serif font-semibold italic">workspace</span>.
                </h2>
                <p className="mt-3 text-white/85">History, extracted fields, JSON, Excel downloads and failed documents — all in the InvoiceAI dashboard.</p>
              </div>
              <button type="button" onClick={() => navigate('/app')} className="btn bg-white px-7 py-3.5 text-base text-primary-dark shadow-lg hover:-translate-y-0.5">
                <LayoutDashboard className="h-5 w-5" /> Open Dashboard <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- Footer */

export function Footer() {
  return (
    <footer className="border-t border-line bg-white">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-5 py-8 text-sm text-muted sm:flex-row sm:px-6">
        <Logo />
        <p>Document-to-Excel pipeline · FreeLLMAPI cloud models or Qwen 2.5 in LM Studio</p>
        <button type="button" onClick={() => scrollToSection('home')} className="font-semibold text-ink hover:text-primary">
          Back to top ↑
        </button>
      </div>
    </footer>
  )
}
