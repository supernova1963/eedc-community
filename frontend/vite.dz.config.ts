// Zweiter Build: die neue Seite («Community-Site: Neu», Schritt A2). Der alte Build bleibt `vite.config.ts`.
//
//   npm run build:dz   → ../backend/static-dz/index.html, ../backend/static-dz/seiten.json und …/assets/…
//                        (so liest es backend/dz/vorschau.py; der Server setzt <base href="/<Pfad>/"> und aus
//                        seiten.json Titel und Beschreibung, Schritt A7)
//   npm run dev:dz     → Entwicklung; /api/dz/… geht an einen lokalen Server unter dem Vorschau-Pfad:
//                        DZ_VORSCHAU_PFAD=<Pfad> [DZ_SERVER=http://127.0.0.1:8080] npm run dev:dz
//
// Kein Tailwind im neuen Teil: die PostCSS-Kette des alten Builds (postcss.config.js) gilt hier nicht.
import { copyFileSync, existsSync, renameSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

const hier = dirname(fileURLToPath(import.meta.url))
const ziel = resolve(hier, '../backend/static-dz')

/** Vite legt den Einstieg als `dz.html` ab; die Vorschau liest `index.html`. Node-Schritt, läuft auf jedem System. */
function einstiegAlsIndex(): Plugin {
  return {
    name: 'dz-einstieg-als-index',
    apply: 'build',
    closeBundle() {
      const von = resolve(ziel, 'dz.html')
      if (existsSync(von)) renameSync(von, resolve(ziel, 'index.html'))
    },
  }
}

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

/** Entwicklung: jede Seitenadresse bekommt `dz.html` (der Router der Seite entscheidet), nicht die alte `index.html`. */
function seitenadressenAufEinstieg(): Plugin {
  const eigene = ['/@', '/src/', '/node_modules/', '/api/']
  return {
    name: 'dz-seitenadressen',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        const url = req.url ?? '/'
        if (req.method === 'GET' && (req.headers.accept ?? '').includes('text/html') && !eigene.some((p) => url.startsWith(p))) {
          req.url = '/dz.html'
        }
        next()
      })
    },
  }
}

const vorschauPfad = process.env.DZ_VORSCHAU_PFAD ?? ''

export default defineConfig({
  root: hier,
  base: './',
  publicDir: false,
  plugins: [react(), einstiegAlsIndex(), tabelleDerSeiten(), seitenadressenAufEinstieg()],
  css: { postcss: { plugins: [] } },
  build: {
    outDir: ziel,
    emptyOutDir: true,
    assetsDir: 'assets',
    rollupOptions: { input: resolve(hier, 'dz.html') },
  },
  server: {
    proxy: {
      '/api/dz': {
        target: process.env.DZ_SERVER ?? 'http://127.0.0.1:8080',
        rewrite: (pfad) => (vorschauPfad ? `/${vorschauPfad}${pfad}` : pfad),
      },
    },
  },
})
