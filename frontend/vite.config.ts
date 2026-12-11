// Build der Seite («Community-Site: Neu»; seit dem Umschalten, Schritt A8, die einzige Oberfläche).
//
//   npm run build   → ../backend/static/index.html, ../backend/static/seiten.json, …/assets/… und die Dateien aus
//                     public/ (robots.txt, favicon.png, eedc-logo.png, og-image.png, Bestätigungs-Datei der Google
//                     Search Console). Der Server (backend/dz/wurzel.py) setzt <base href="/"> und aus seiten.json
//                     Titel, Beschreibung und die Angaben für Verweis-Karten.
//   npm run dev     → Entwicklung; /api/dz/… geht an einen lokalen Server: [DZ_SERVER=http://127.0.0.1:8080] npm run dev
//
// Kein Tailwind: die Seite trägt ihr eigenes CSS (src/dz/dz.css); keine PostCSS-Kette.
import { copyFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

const hier = dirname(fileURLToPath(import.meta.url))
const ziel = resolve(hier, '../backend/static')

/** Schritt A7: die Tabelle der Seiten neben `index.html` — der Server liest sie dort (im Image gibt es `src/` nicht). */
function tabelleDerSeiten(): Plugin {
  return {
    name: 'dz-tabelle-der-seiten',
    apply: 'build',
    closeBundle() {
      copyFileSync(resolve(hier, 'src/dz/seiten.json'), resolve(ziel, 'seiten.json'))
    },
  }
}

export default defineConfig({
  root: hier,
  base: './',
  plugins: [react(), tabelleDerSeiten()],
  css: { postcss: { plugins: [] } },
  build: {
    outDir: ziel,
    emptyOutDir: true,
    assetsDir: 'assets',
  },
  server: {
    proxy: {
      '/api/dz': process.env.DZ_SERVER ?? 'http://127.0.0.1:8080',
    },
  },
})
