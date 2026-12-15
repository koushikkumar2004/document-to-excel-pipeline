import { AnimatePresence, motion } from 'framer-motion'
import { useEffect } from 'react'
import { InvoiceStoreProvider } from './lib/store'
import { useRoute } from './lib/router'
import LandingPage from './landing/LandingPage'
import DashboardLayout from './dashboard/DashboardLayout'

export default function App() {
  const route = useRoute()

  useEffect(() => {
    if (route.page === 'app') window.scrollTo({ top: 0 })
  }, [route.page])

  return (
    <InvoiceStoreProvider>
      <AnimatePresence mode="wait">
        {route.page === 'landing' ? (
          <motion.div key="landing" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }}>
            <LandingPage />
          </motion.div>
        ) : (
          <motion.div key="app" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }}>
            <DashboardLayout route={route} />
          </motion.div>
        )}
      </AnimatePresence>
    </InvoiceStoreProvider>
  )
}
