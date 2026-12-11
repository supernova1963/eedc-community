// Schritt A7, Wächter gegen die doppelte Rundung: jede gestellte Beispieldatei (frontend/src/dz/beispiele/gestellt-*.json:
// erfundene Zahlen, erfundener Stand 2030) wird mit ihrer Seite gerendert. `zahl` ist im Testlauf ein Fehler, wenn ein
// Wert mehr Stellen trägt, als die Seite zeigt (format.ts) — die Seite rundet nicht, sie formatiert. Dass die Dateien
// nicht mehr Stellen tragen als die echte Antwort, prüft der Server (backend/tests/test_dz_lage.py).
import { cleanup, render, screen } from '@testing-library/react'
import { Component, type ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ROUTER_ZUKUNFT, Rahmen } from '../App'

const DATEIEN = import.meta.glob<unknown>('../beispiele/gestellt-*.json', { eager: true, import: 'default' })

/** Route der Antwort → Pfad der Seite. */
const SEITE: Record<string, string> = {
  lage: '/', photovoltaik: '/photovoltaik', balkonkraftwerk: '/balkonkraftwerk', wetter: '/prognose-und-wetter',
  speicher: '/speicher', waermepumpe: '/waermepumpe', emobilitaet: '/e-mobilitaet', rechner: '/anlage-wie-meine',
  methode: '/daten-und-methode',
}

let antwort: unknown = null
let fehler: string[] = []

beforeEach(() => {
  fehler = []
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(antwort), {
    status: 200, headers: { 'Content-Type': 'application/json' },
  })))
  vi.spyOn(console, 'error').mockImplementation((...teile: unknown[]) => { fehler.push(teile.map(String).join(' ')) })
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function route(datei: string): string {
  const name = datei.replace(/^.*gestellt-/, '').replace(/\.json$/, '')
  const r = Object.keys(SEITE).find((k) => name.startsWith(`${k}-`))
  if (!r) throw new Error(`keine Seite für ${datei}`)
  return r
}

/** Fängt einen Fehler beim Rendern auf, merkt seinen Text und zeigt statt der Seite ein Zeichen. */
class Auffang extends Component<{ children: ReactNode }, { fehler: boolean }> {
  state = { fehler: false }
  static getDerivedStateFromError() {
    return { fehler: true }
  }
  componentDidCatch(e: Error) {
    fehler.push(e.message)
  }
  render() {
    return this.state.fehler ? <p>Fehler beim Rendern</p> : this.props.children
  }
}

async function rendern(inhalt: unknown, pfad: string) {
  antwort = inhalt
  render(
    <Auffang>
      <MemoryRouter initialEntries={[pfad]} future={ROUTER_ZUKUNFT}>
        <Rahmen />
      </MemoryRouter>
    </Auffang>,
  )
  // Die Statusleiste steht, sobald die Antwort da ist; ein Fehler beim Rendern ersetzt die Seite durch das Zeichen.
  await screen.findByText(/^(Monatswerte|Fehler beim Rendern)$/, {}, { timeout: 3000 })
}

const stellenFehler = () => fehler.filter((f) => f.includes('mehr Stellen'))

describe('Beispieldateien: keine Stelle mehr, als die Seite zeigt (Schritt A7)', () => {
  it('jede Datei mit ihrer Seite — alle 9 Routen, keine zeigt einen Wert mit weniger Stellen, als er trägt; Gegenprobe', async () => {
    const namen = Object.keys(DATEIEN).sort()
    expect(namen.length).toBeGreaterThanOrEqual(31)
    expect(new Set(namen.map(route))).toEqual(new Set(Object.keys(SEITE)))
    for (const datei of namen) {
      await rendern(DATEIEN[datei], SEITE[route(datei)])
      expect(stellenFehler(), datei).toEqual([])
      expect(screen.getByText('Monatswerte'), datei).toBeInTheDocument()
      cleanup()
    }
    // Gegenprobe im selben Test: eine Stelle mehr am Ertrag je kWp der Monatszahl (eine Stelle) wird rot.
    const datei = namen.find((d) => d.endsWith('gestellt-lage-vorgabe.json'))!
    const mehr = JSON.parse(JSON.stringify(DATEIEN[datei]))
    mehr.monatszahl.ertrag_je_kwp.zeitraum.wert += 0.05
    // Der Fehler beim Rendern ist hier erwartet; jsdom meldet ihn zusätzlich als Fenster-Fehler, der hier abgefangen wird.
    const auffangen = (e: ErrorEvent) => e.preventDefault()
    window.addEventListener('error', auffangen)
    await rendern(mehr, '/')
    window.removeEventListener('error', auffangen)
    expect(stellenFehler().length).toBeGreaterThan(0)
    expect(stellenFehler()[0]).toMatch(/zahl\([\d.]+, 1\)/)
    expect(screen.getByText('Fehler beim Rendern')).toBeInTheDocument()
  }, 60_000)
})
