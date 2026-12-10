// Vorbereitung der Tests (vitest, jsdom): Matcher von jest-dom, Aufräumen nach jedem Test, ResizeObserver für Recharts.
import '@testing-library/jest-dom/vitest'

import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => {
  cleanup()
  document.head.querySelectorAll('base').forEach((b) => b.remove())
})

class OhneBeobachtung {
  observe() {}
  unobserve() {}
  disconnect() {}
}

if (!('ResizeObserver' in globalThis)) {
  ;(globalThis as unknown as { ResizeObserver: typeof OhneBeobachtung }).ResizeObserver = OhneBeobachtung
}
