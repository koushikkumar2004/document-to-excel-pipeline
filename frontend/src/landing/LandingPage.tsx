import Navbar from './Navbar'
import Hero from './Hero'
import { About, DashboardCta, Footer, Technology, TrySection, Workflow } from './Sections'

export default function LandingPage() {
  return (
    <div className="min-h-screen">
      <Navbar />
      <main>
        <Hero />
        <About />
        <Technology />
        <Workflow />
        <TrySection />
        <DashboardCta />
      </main>
      <Footer />
    </div>
  )
}
