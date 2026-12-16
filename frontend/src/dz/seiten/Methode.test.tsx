// Seiten «Daten und Methode», «Datenschutz» und «Impressum» (Schritt A7) an gestellten Antworten der Route «Methode»
// (frontend/src/dz/beispiele/gestellt-methode-*.json: erfundener Stand 2030). Geprüft: Sätze mit einer Schwelle bei
// «ab einer Anlage» im Wortlaut, bei anderer Schwelle ohne Satz über eine einzelne Anlage, ohne Antwort ohne Zahl;
// Grenzen der Tabelle gegen die Klassengrenzen der Route; offene Dateien als relative Links; Fuß; Titel im Browser;
// jede Adresse des Routers steht in der Tabelle der Seiten und umgekehrt; das Impressum lädt nichts.
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import datenschutzQuelle from './Datenschutz.tsx?raw'
import appQuelle from '../App.tsx?raw'
import { ROUTER_ZUKUNFT, Rahmen } from '../App'
import methodeFehlt from '../beispiele/gestellt-methode-fehlt.json'
import methodeSchwellen from '../beispiele/gestellt-methode-schwellen.json'
import methodeVorgabe from '../beispiele/gestellt-methode-vorgabe.json'
import { SEITEN_TABELLE } from '../seitenTabelle'
import { FUSS_VERWEISE } from '../teile/Fuss'
import { FUNDSTELLEN, GITHUB, OFFENE_DATEIEN, dateiAdresse } from './DatenUndMethode'

const abrufe: string[] = []
let antwort: unknown = methodeVorgabe
let status = 200

beforeEach(() => {
  abrufe.length = 0
  antwort = methodeVorgabe
  status = 200
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    abrufe.push(url)
    return new Response(JSON.stringify(antwort), { status, headers: { 'Content-Type': 'application/json' } })
  }))
})
afterEach(() => vi.unstubAllGlobals())

function oeffnen(adresse: string) {
  render(
    <MemoryRouter initialEntries={[adresse]} future={ROUTER_ZUKUNFT}>
      <Rahmen />
    </MemoryRouter>,
  )
}

const text = () => (document.body.textContent ?? '').replace(/[  ]/g, ' ')
const schwellenSaetze = () => Array.from(document.querySelectorAll('.schwelle')).map((e) => (e.textContent ?? '').trim())

const WORTLAUT_METHODE = [
  'Eine Zahl erscheint, sobald eine Anlage sie trägt; die «mittlere Hälfte» ab zwei Anlagen. Manche Werte sind deshalb der Wert einer einzelnen Anlage — ohne Namen und ohne Adresse, mit Bundesland und Größenklasse. Wie belastbar eine Zahl ist, sagt ihre Anlagenzahl.',
  'Hat eine Gruppe nur eine Anlage, ist die gezeigte Zahl ihr Wert. Wer Zahlen verschiedener Gruppen oder verschiedener Tage gegeneinander rechnet, kann auch sonst auf den Wert einer einzelnen Anlage kommen.',
  'Zeilen aus einer einzigen Anlage kommen vor.',
]
const WORTLAUT_DATENSCHUTZ = [
  'Die Auswertungen sind öffentlich. Dabei können Werte einer einzelnen Anlage erscheinen — ohne Namen und Adresse, mit Bundesland und Größenklasse.',
  'Eine Zahl erscheint, sobald eine Anlage sie trägt. Besteht eine Gruppe — etwa ein Bundesland in einem Monat — aus einer einzigen Anlage, ist die gezeigte Zahl der Wert dieser Anlage.',
]

describe('Seite «Daten und Methode»', () => {
  it('ab einer Anlage: Sätze im Wortlaut; Grenzen und offene Dateien aus der Route; Stand der Reihe; Links', async () => {
    oeffnen('/daten-und-methode')
    expect(await screen.findByText(/sobald eine Anlage sie trägt/)).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/methode'])
    expect(schwellenSaetze()).toEqual(WORTLAUT_METHODE)
    expect(screen.getByRole('heading', { level: 1, name: 'Daten und Methode' })).toBeInTheDocument()
    expect(document.querySelector('.strip')).not.toBeNull()
    // Größenklassen: die Grenzen der Tabelle sind die Klassengrenzen der Route.
    const grenzen = Array.from(document.querySelectorAll('[data-grenze]')).map((e) => Number(e.getAttribute('data-grenze')))
    expect(grenzen).toEqual(methodeVorgabe.groessenklassen.grenzen)
    expect(FUNDSTELLEN.map((f) => f.grenze)).toEqual(methodeVorgabe.groessenklassen.grenzen)
    // Offene Daten: relative Links, dieselben Dateien und Formate wie die Route.
    const links = Array.from(document.querySelectorAll('table.offene-daten a')).map((a) => a.getAttribute('href'))
    const erwartet = methodeVorgabe.offene_daten.flatMap((d) => d.formate.map((e) => dateiAdresse(d.name, e)))
    expect(links).toEqual(erwartet)
    expect(links.every((l) => l !== null && /^api\/dz\/export\/[a-z]+\.(csv|json)$/.test(l))).toBe(true)
    expect(OFFENE_DATEIEN.map((d) => d.name)).toEqual(methodeVorgabe.offene_daten.map((d) => d.name))
    expect(text()).toContain('Jede Monatsreihe der Seiten für die ganze Community; Ertrag je kWp und Ertrag gegen Soll auch je Region und je Größenklasse')
    // Stand des Wetterdienstes an der Seite, wenn die Reihe vorliegt.
    expect(text()).not.toContain('Die Reihe des Deutschen Wetterdienstes liegt noch nicht vor.')
    // Quellenzeile ohne abgeleitete Werte: «Quelle: …», nicht «Datenbasis: …».
    expect(Array.from(document.querySelectorAll('p.quelle')).map((q) => (q.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ').trim()))
      .toEqual(['Quelle: Deutscher Wetterdienst, Gebietsmittel · CC BY 4.0 · Stand 02.04.2030'])
    expect(screen.getByRole('link', { name: 'eedc ansehen' }).getAttribute('href')).toBe(GITHUB)
    expect(text()).not.toMatch(/Vorschau|vorschau/)
    // «Wie die Zahlen entstehen» (Gernot 16.12.2026): eine Regel für mehrere Monate, drei Ausnahmen als Liste.
    const zahlen = document.getElementById('zahlen')!
    const absaetze = Array.from(zahlen.querySelectorAll('p.fn > b, ul.cl b')).map((b) => b.textContent)
    expect(absaetze).toEqual(['Mehrere Monate.', 'Autarkie und Eigenverbrauch.', 'Ausnahmen.', 'Jahr auf «Prognose & Wetter».',
      'Hochrechnung.', 'Jahresertrag.', 'Vorläufig.', 'Unmögliche Mengen.', 'Rundung.'])
    const z = (zahlen.textContent ?? '').replace(/\s+/g, ' ')
    expect(z).toContain('Fehlende Monate werden nicht aufgefüllt. Summen zählen jede Anlage mit den Monaten, die sie gesendet hat.')
    expect(z).toContain('Für einen einzelnen Monat steht der Prozentwert, den eedc gesendet hat.')
    expect(z).toContain('Ausnahmen. Drei Zahlen entstehen anders:')
    expect(z).toContain('Ertrag und Soll seit Januar sind die laufende Summe der Monatswerte. Der Monatswert ist der Median der Anlagen, die diesen Monat gesendet haben.')
    expect(z).toContain('Für das laufende Jahr: der Ertrag bis zum letzten Monat plus das Soll der restlichen Monate. Sie ist als abgeleitet gekennzeichnet und keine Vorhersage.')
    expect(z).not.toMatch(/mit jedem Monat|Abgeleitet\.|Hat eine Anlage nur einen Teil/)
  })

  it('andere Schwelle (3 / 5): kein Satz über eine einzelne Anlage', async () => {
    antwort = methodeSchwellen
    oeffnen('/daten-und-methode')
    expect((await screen.findAllByText(/ab 3 Anlagen/)).length).toBeGreaterThan(0)
    const saetze = schwellenSaetze()
    expect(saetze).toHaveLength(3)
    for (const s of saetze) expect(s).not.toMatch(/sobald eine Anlage|einzigen Anlage|nur eine Anlage|auch sonst/)
    expect(saetze[0]).toContain('ab 5 Anlagen')
    expect(saetze[2]).toBe('Jede Zeile beruht auf mindestens 3 Anlagen.')
  })

  it('ohne Antwort der Route (500): Sätze ohne Zahl, Seite und Tabellen stehen', async () => {
    status = 500
    antwort = { detail: 'x' }
    oeffnen('/daten-und-methode')
    expect(await screen.findByRole('heading', { level: 1, name: 'Daten und Methode' })).toBeInTheDocument()
    await vi.waitFor(() => expect(abrufe).toEqual(['/api/dz/methode']))
    const saetze = schwellenSaetze()
    expect(saetze).toHaveLength(3)
    for (const s of saetze) expect(s).not.toMatch(/\d/)
    expect(document.querySelectorAll('[data-grenze]')).toHaveLength(FUNDSTELLEN.length)
    expect(document.querySelectorAll('table.offene-daten a')).toHaveLength(6)
  })

  it('Reihe fehlt: der Satz zur fehlenden Reihe steht an der Seite', async () => {
    antwort = methodeFehlt
    oeffnen('/daten-und-methode')
    expect(await screen.findByText(/sobald eine Anlage sie trägt/)).toBeInTheDocument()
    expect(text()).toContain('Die Reihe des Deutschen Wetterdienstes liegt noch nicht vor.')
  })

  it('Sprungmarke #mitmachen führt nach dem Laden zur Stelle', async () => {
    const gesprungen: string[] = []
    const vorher = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = function (this: Element) { gesprungen.push(this.id) }
    try {
      oeffnen('/daten-und-methode#mitmachen')
      expect(await screen.findByText(/sobald eine Anlage sie trägt/)).toBeInTheDocument()
      expect(gesprungen).toContain('mitmachen')
    } finally {
      Element.prototype.scrollIntoView = vorher
    }
  })
})

describe('Seiten «Datenschutz» und «Impressum»', () => {
  it('Datenschutz: Sätze mit Schwelle im Wortlaut, elf Abschnitte, Stand; Gegenprobe Schwelle 3', async () => {
    oeffnen('/datenschutz')
    expect(await screen.findByText(/sobald eine Anlage sie trägt/)).toBeInTheDocument()
    expect(schwellenSaetze()).toEqual(WORTLAUT_DATENSCHUTZ)
    expect(Array.from(document.querySelectorAll('h2.pt')).map((h) => h.textContent?.split('.')[0])).toEqual(
      ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11'])
    expect(text()).toContain('Stand: Dezember 2026')
    expect(screen.getByRole('heading', { level: 3, name: 'Zusammenfassung' })).toBeInTheDocument()
    expect(text()).not.toContain('Anonymität hat Priorität')
    expect(text()).not.toMatch(/Absatz offen|offen:/)
    expect(document.title).toBe(SEITEN_TABELLE.seiten.find((s) => s.pfad === '/datenschutz')?.titel)
    // Schritt A8: Löschfrist der IP-Einträge (backend/core/ip_loeschfrist.py) in 3.4 und 6, Weg zum Löschen in 7 mit den
    // Bezeichnungen der App. Gegenprobe: die Fassungen von A7 stehen nicht mehr da.
    expect(text()).toContain('Diese Einträge werden nach spätestens einer Stunde gelöscht.')
    const ipZeile = Array.from(document.querySelectorAll('tr')).find((z) => z.cells[0]?.textContent === 'IP-Adresse bei Lösch-Anfragen')
    expect(ipZeile?.cells[1]?.textContent).toBe('Höchstens eine Stunde')
    expect(text()).toContain(
      'Sie können Ihre Daten jederzeit in eedc unter «Einstellungen → Stammdaten → Community-Share» mit der Schaltfläche ' +
      '«Geteilte Daten löschen» oder durch Kontakt löschen lassen.')
    for (const alt of ['und die nächste Lösch-Anfrage eintrifft', 'entfernt mit der nächsten Lösch-Anfrage', 'EEDC'])
      expect(text()).not.toContain(alt)
  })

  it('Datenschutz bei Schwelle 3: kein Satz über eine einzelne Anlage', async () => {
    antwort = methodeSchwellen
    oeffnen('/datenschutz')
    expect((await screen.findAllByText(/mindestens 3 Anlagen/)).length).toBeGreaterThan(0)
    expect(schwellenSaetze()).toHaveLength(2)
    for (const s of schwellenSaetze()) expect(s).not.toMatch(/einzelnen Anlage|einzigen Anlage|sobald eine Anlage/)
  })

  it('Impressum lädt nichts; DDG statt TMG, «eedc»; Name, Anschrift und Kontakt wie unter «Verantwortlicher» im Datenschutz', async () => {
    oeffnen('/impressum')
    expect(await screen.findByRole('heading', { level: 1, name: 'Impressum' })).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 20))
    expect(abrufe).toEqual([])
    // Schritt A8 (Entwurf): Gegenprobe — die Fassung von A7 nannte «§ 5 TMG», «§ 7 Abs. 1 TMG», «§§ 8 bis 10 TMG», «EEDC».
    expect(screen.getByRole('heading', { level: 2, name: 'Angaben gemäß § 5 DDG' })).toBeInTheDocument()
    expect(text()).toContain(
      'Für eigene Inhalte auf diesen Seiten bin ich nach den allgemeinen Gesetzen verantwortlich. Nach § 7 Abs. 1 DDG in ' +
      'Verbindung mit den Artikeln 4 bis 8 der Verordnung (EU) 2022/2065 bin ich als Diensteanbieter jedoch nicht verpflichtet,')
    expect(text()).not.toMatch(/TMG|EEDC/)
    expect(text()).toContain('eedc Community ist Teil des eedc-Projekts (Energie Effizienz Data Center)')
    // Zeichengleich zu Abschnitt 2 «Verantwortlicher» der Datenschutz-Seite (bis zum Umschalten verglichen mit dem
    // damaligen Impressum, frontend/src/pages/Impressum.tsx, entfernt in Schritt A8): die Absätze unter «Angaben gemäß»
    // und «Verantwortlich», die Mail-Adresse.
    const abschnitt2 = datenschutzQuelle.slice(datenschutzQuelle.indexOf('2. Verantwortlicher'))
    const verantwortlicher = (abschnitt2.match(/<b>([^<]+)<\/b>((?:<br \/>[^<]+)+)/) ?? [])
    const heute = (n: number) => [verantwortlicher[1], ...(verantwortlicher[2] ?? '').split('<br />').slice(1)]
      .map((z) => (z ?? '').trim()).slice(0, n)
    expect(heute(4)).toHaveLength(4)
    const neu = (ab: string) => {
      const h2 = Array.from(document.querySelectorAll('h2')).find((h) => h.textContent?.startsWith(ab))
      return (h2?.nextElementSibling?.innerHTML ?? '').replace(/<\/?b>/g, '').split('<br>')
    }
    expect(neu('Angaben gemäß')).toEqual(heute(4))
    expect(neu('Verantwortlich')).toEqual(heute(3))
    expect(neu('Angaben gemäß')).toHaveLength(4)
    expect(document.querySelector('a[href^="mailto:"]')?.getAttribute('href')).toBe(abschnitt2.match(/href="(mailto:[^"]+)"/)?.[1])
  })
})

describe('Fuß, Titel im Browser, Tabelle der Seiten', () => {
  it('der Fuß trägt vier Verweise mit ihren Zielen', async () => {
    oeffnen('/impressum')
    const fuss = await screen.findByRole('navigation', { name: 'Rechtliches' })
    expect(Array.from(fuss.querySelectorAll('a')).map((a) => [a.textContent, a.getAttribute('href')])).toEqual(
      FUSS_VERWEISE.map((v) => [v.name, v.ziel]))
    expect(FUSS_VERWEISE.map((v) => v.name)).toEqual(['Daten und Methode', 'Datenschutz', 'Impressum', 'Mitmachen mit eedc'])
  })

  it('document.title je Seite aus der Tabelle; unbekannte Adresse «nicht gefunden»', async () => {
    for (const s of SEITEN_TABELLE.seiten.filter((e) => e.pfad === '/impressum' || e.pfad === '/daten-und-methode')) {
      document.title = ''
      const { unmount } = render(
        <MemoryRouter initialEntries={[s.pfad]} future={ROUTER_ZUKUNFT}><Rahmen /></MemoryRouter>)
      await vi.waitFor(() => expect(document.title).toBe(s.titel))
      unmount()
    }
    oeffnen('/gibt-es-nicht')
    await vi.waitFor(() => expect(document.title).toBe('Seite nicht gefunden – eedc Community'))
    expect(SEITEN_TABELLE.unbekannt).toBe('Seite nicht gefunden – eedc Community')
  })

  it('jede Adresse des Routers steht in der Tabelle der Seiten und umgekehrt', () => {
    const imRouter = Array.from(appQuelle.matchAll(/path="([^"]+)"/g)).map((m) => m[1]).filter((p) => p !== '*')
    expect(new Set(imRouter)).toEqual(new Set(SEITEN_TABELLE.seiten.map((s) => s.pfad)))
    expect(imRouter).toHaveLength(SEITEN_TABELLE.seiten.length)
  })
})
