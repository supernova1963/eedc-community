// Tests der neuen Seite («Community-Site: Neu», ab Schritt A2): nur frontend/src/dz/.
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  css: { postcss: { plugins: [] } },
  test: {
    environment: 'jsdom',
    include: ['src/dz/**/*.test.{ts,tsx}'],
    setupFiles: ['src/dz/test/setup.ts'],
  },
})
