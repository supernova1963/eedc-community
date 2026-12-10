// Seite «Anlage wie meine» (Schritt A5) an gestellten Antworten (frontend/src/dz/beispiele/gestellt-rechner-*.json: erfundene
// Zahlen einer Testwelt, Stand 2030 — keine Antwort des Bestands, Bau-Konzept §2 Regel 18). Dass die gestellten Dateien die
// Form der echten Antwort haben, prüft der Server (backend/tests/test_dz_lage.py::test_gestellte_beispiele_haben_die_form_der_antwort).
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ROUTER_ZUKUNFT, Rahmen } from '../App'
import erweitert from '../beispiele/gestellt-rechner-erweitert.json'
import verbreitert from '../beispiele/gestellt-rechner-verbreitert.json'
import vorgabe from '../beispiele/gestellt-rechner-vorgabe.json'
import zwoelf from '../beispiele/gestellt-rechner-zwoelf.json'
import { wenigerAls } from '../wert'

const abrufe: string[] = []
let antwortJe: (url: string) => unknown = () => ({})

beforeEach(() => {
  abrufe.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    abrufe.push(url)
    return new Response(JSON.stringify(antwortJe(url)), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
})
afterEach(() => vi.unstubAllGlobals())

function oeffnen(adresse: string, antwort: (url: string) => unknown) {
  antwortJe = antwort
  render(
    <MemoryRouter initialEntries={[adresse]} future={ROUTER_ZUKUNFT}>
      <Rahmen />
    </MemoryRouter>,
  )
}

/** Text mit gewöhnlichen Leerzeichen (vor Einheiten und in Tausendern stehen geschützte). */
const rein = (t: string | null | undefined) => (t ?? '').replace(/[  ]/g, ' ')
const text = () => rein(document.body.textContent)
const titelDerFlaechen = () => Array.from(document.querySelectorAll('h2.pt')).map((h) => h.textContent)
const zeilen = () => Array.from(document.querySelectorAll('.erg')).map((z) => z.getAttribute('data-zeile'))
const zeile = (name: string) => document.querySelector(`.erg[data-zeile="${name}"]`) as HTMLElement
const merkmal = (m: string) => document.querySelector(`.fld[data-merkmal="${m}"]`) as HTMLElement
/** Der Satz unter der Mindestgruppe — aus dem Kopf der gestellten Antwort über die eine Stelle (`wert.tsx`), nicht hier
 *  festgeschrieben; bei Mindestgruppe eins «keine Anlage» (Schritt A5b). */
const WENIGER = wenigerAls(vorgabe.kopf.mindestgruppe)
const VERBOTEN = /Größte|größte|Höchst|höchst|kleinste|niedrigst|Jahresertrag bei|Erwarteter Ertrag|heute vorhanden/

describe('Seite «Anlage wie meine»', () => {
  it('Vorgabe: jede Fläche, Satz der Gruppe, Durchschnitt-Zeile, Verweise der Bauteile, nur die eigenen Filter im Abruf', async () => {
    oeffnen('/anlage-wie-meine?k=alle&b=x', () => vorgabe)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(titelDerFlaechen()).toEqual(['Merkmale', 'Vergleichsgruppe', 'Was diese Anlagen leisten', 'Ertrag je kWp je Monat',
      'Autarkie je Monat'])
    expect(abrufe).toEqual(['/api/dz/rechner'])
    expect(text()).toContain('davon 5 mit Daten im November 2030')
    expect(text()).toContain('Genug Anlagen für alle gewählten Merkmale.')
    // Die Vorgabe-Klasse der Antwort ist gewählt; Merkmale ohne Wahl stehen auf «egal».
    expect(within(merkmal('g')).getByRole('button', { name: 'bis 10' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(merkmal('wp')).getByRole('button', { name: 'egal' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(merkmal('r')).getAllByRole('button').map((b) => b.textContent)).toEqual(
      ['egal', 'Berlin', 'Bayern', 'Hessen', 'Nordrhein-Westfalen'])   // ab einer Anlage wählbar, kein «übrige»
    // Zeilen: die vier festen, die Bauteile mit Wert; Durchschnitt und Anlagenzahl klein unter dem Median.
    expect(zeilen()).toEqual(['jahresertrag', 'ertrag', 'autarkie', 'eigenverbrauch', 'speicher-anteil', 'speicher-kapazitaet',
      'speicher-wirkungsgrad', 'wp-anteil', 'wp-arbeitszahl', 'wp-strom', 'eauto-anteil', 'wallbox-anteil', 'wallbox-ladung',
      'wallbox-sonne', 'eauto-verbrauch'])
    expect(rein(zeile('wallbox-sonne').textContent)).toContain('35,7%Durchschnitt 37,3 · 5 Anlagen')
    expect(rein(zeile('wp-anteil').textContent)).toContain('8 von 9 Anlagen')
    expect(zeile('ertrag').querySelectorAll('[data-teil="band"]')).toHaveLength(1)
    expect(within(zeile('speicher-anteil')).getByRole('link').getAttribute('href')).toBe('/speicher?k=alle&b=x')
    expect(within(zeile('jahresertrag')).queryByRole('link')).toBeNull()
    expect(text()).toContain('Die eigene Anlage zeigt eedc in der App.')
    expect(text()).not.toContain('steht deine eigene Anlage')
    expect(text()).toContain('Grenzen bei 2, 7, 10, 15, 25, 30 und 40 kWp')
    expect(text()).not.toContain('teilt die größte Gruppe')
    expect(text()).not.toMatch(VERBOTEN)
    expect(document.querySelector('.chip')).toBeNull()   // keine Marken «heute vorhanden» / «Beispiel»
    expect(rein(zeile('autarkie').querySelector('.xax')?.textContent)).toBe('0 %100 %')   // feste Grenzen der Seite
    expect(document.querySelector('[data-teil="median-gemerkt"]')).toBeNull()
  })

  it('Erweitert: Hinweis mit den weggelassenen Merkmalen aus der Antwort, die Knopfreihen sagen es auch', async () => {
    oeffnen('/anlage-wie-meine?g=bis-10&r=HE&wp=nein&z=2030-11', () => erweitert)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/rechner?z=2030-11&g=bis-10&r=HE&wp=nein'])
    expect(text()).toContain('Keine Anlage mit genau diesen Merkmalen und Daten im Zeitraum. Nicht berücksichtigt: Region, Wärmepumpe.')
    expect(text()).toContain('Gibt es zu einer Auswahl keine Anlage mit Daten im Zeitraum, lässt die Seite Merkmale weg')
    for (const m of ['r', 'wp']) {
      expect(merkmal(m)).toHaveClass('weg')
      expect(merkmal(m).textContent).toContain('für diese Gruppe nicht berücksichtigt')
    }
    expect(merkmal('a')).not.toHaveClass('weg')
    expect(within(merkmal('r')).getByRole('button', { name: 'Hessen' })).toHaveAttribute('aria-pressed', 'true')
    // Der Satz der Gruppe nennt nur, was berücksichtigt ist.
    const satz = screen.getByRole('heading', { name: 'Vergleichsgruppe' }).closest('section')!.querySelector('.ps')!.textContent
    expect(satz).toBe('bis 10 kWp')
  })

  it('Verbreiterte Klasse mit ihrem Namen, «weniger als … Anlagen», Bauteil-Zeilen ohne Wert fehlen', async () => {
    oeffnen('/anlage-wie-meine?g=ueber-10', () => verbreitert)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(text()).toContain('Die Größe umfasst deshalb «alle».')
    expect(merkmal('g').textContent).toContain('verbreitert auf alle')
    expect(within(merkmal('g')).getByRole('button', { name: 'über 10' })).toHaveAttribute('aria-pressed', 'true')
    expect(rein(zeile('autarkie').textContent)).toContain(WENIGER)
    expect(rein(zeile('eigenverbrauch').textContent)).toContain(WENIGER)
    expect(zeilen()).not.toContain('wp-arbeitszahl')
    expect(zeilen()).not.toContain('wallbox-sonne')
    expect(zeilen()).toContain('wp-anteil')
  })

  it('«12 Monate»: Autarkie und Eigenverbrauch ohne Wert mit dem Satz zu einem Monat; «mit Daten in jedem Monat»', async () => {
    oeffnen('/anlage-wie-meine?z=12m', () => zwoelf)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(rein(zeile('autarkie').textContent)).toContain('nur für einen einzelnen Monat')
    expect(zeile('autarkie').querySelector('.rng')).toBeNull()
    // Schritt A5b: eine Gruppe aus einer Anlage mit Daten (Berlin) bleibt stehen; die Seite sagt es, die Zahl aus der Antwort.
    expect(text()).toContain('davon 1 mit Daten in jedem Monat, November 2029 bis Oktober 2030')
    expect(text()).toContain('Die Vergleichsgruppe ist eine einzelne Anlage.')
    expect(text()).not.toContain('Genug Anlagen für alle gewählten Merkmale.')
    expect(rein(zeile('ertrag').textContent)).toContain('Anlagen mit jedem Monat des Zeitraums')
    expect(rein(zeile('ertrag').textContent)).toContain('Durchschnitt 120 · 1 Anlage')
    expect(zeile('ertrag').querySelectorAll('[data-teil="band"]')).toHaveLength(0)   // bei einer Anlage kein Band
    // Einzahl neben der großen Zahl der Gruppe (über `anlagenWort`), keine «1 Anlagen».
    const gruppe = screen.getByRole('heading', { name: 'Vergleichsgruppe' }).closest('section')!
    expect(rein(gruppe.querySelector('.hero')?.textContent)).toBe('1Anlage')
    expect(text()).not.toMatch(/\b1 ?Anlagen/)
  })

  it('Gegenprobe Einzahl: eine Gruppe aus mehreren Anlagen trägt «Anlagen»', async () => {
    oeffnen('/anlage-wie-meine', () => vorgabe)
    const gruppe = (await screen.findByRole('heading', { name: 'Vergleichsgruppe' })).closest('section')!
    expect(rein(gruppe.querySelector('.hero')?.textContent)).toMatch(/^\d+Anlagen$/)
  })

  it('Die Sätze folgen der Mindestgruppe der Antwort: bei drei der alte Hinweis «Zu wenige Anlagen …»', async () => {
    const drei = JSON.parse(JSON.stringify(erweitert))
    drei.kopf.mindestgruppe = 3
    oeffnen('/anlage-wie-meine?g=bis-10&r=HE&wp=nein&z=2030-11', () => drei)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(text()).toContain('Zu wenige Anlagen mit genau diesen Merkmalen und Daten im Zeitraum. Nicht berücksichtigt: Region, Wärmepumpe.')
    expect(text()).toContain('eine Klasse mit weniger als 3 Anlagen ist mit ihrem Nachbarn zusammengelegt')
    expect(text()).toContain('Jede gezeigte Zahl beruht auf mindestens 3 Anlagen.')
    expect(text()).not.toContain('manchmal ist es eine einzige')
  })

  it('Block `null` erscheint nicht (Speicher «ohne» in der Antwort)', async () => {
    const ohne = JSON.parse(JSON.stringify(vorgabe))
    ohne.leistung.speicher = null
    oeffnen('/anlage-wie-meine', () => ohne)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(zeilen().filter((z) => z?.startsWith('speicher'))).toEqual([])
    expect(document.querySelector('.erg a[href^="/speicher"]')).toBeNull()
    expect(zeilen()).toContain('wp-anteil')   // Gegenprobe: die anderen Blöcke bleiben
  })

  it('Ein Klick auf ein Merkmal schreibt die Adresse und ruft neu ab', async () => {
    oeffnen('/anlage-wie-meine?r=NW', () => vorgabe)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    await act(async () => fireEvent.click(within(merkmal('wp')).getByRole('button', { name: 'mit' })))
    await act(async () => fireEvent.click(within(merkmal('g')).getByRole('button', { name: 'über 10' })))
    await act(async () => fireEvent.click(within(merkmal('r')).getByRole('button', { name: 'egal' })))
    expect(abrufe).toEqual(['/api/dz/rechner?r=NW', '/api/dz/rechner?r=NW&wp=ja', '/api/dz/rechner?g=ueber-10&r=NW&wp=ja',
      '/api/dz/rechner?g=ueber-10&wp=ja'])
  })

  it('«merken» schreibt `m`, löst die zweite Anfrage aus und zeigt die graue Marke; «lösen» entfernt `m` — keine Differenz', async () => {
    oeffnen('/anlage-wie-meine?z=2030-11', (url) => (url.includes('g=ueber-10') ? verbreitert : vorgabe))
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Gruppe merken und vergleichen' })))
    // Gemerkt sind die Merkmale der Auswahl (die Größe mit ihrem Schlüssel), ohne Zeitraum; abgerufen mit dem aktuellen.
    expect(abrufe).toEqual(['/api/dz/rechner?z=2030-11', '/api/dz/rechner?z=2030-11&g=bis-10'])
    expect(await screen.findByText(/^Gemerkt:/)).toBeInTheDocument()
    expect(document.querySelectorAll('[data-teil="median-gemerkt"]').length).toBeGreaterThan(5)
    expect(rein(zeile('jahresertrag').textContent)).toContain('gemerkt 120')
    expect(screen.getByRole('button', { name: 'Diese Gruppe stattdessen merken' })).toBeInTheDocument()
    expect(text()).not.toMatch(/\(\+|\(−|\(-\d/)
    // Eine andere Größe wählen, dann eine Gruppe mit Zeilen ohne Wert merken: «in der gemerkten Gruppe weniger als … Anlagen».
    await act(async () => fireEvent.click(within(merkmal('g')).getByRole('button', { name: 'über 10' })))
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Diese Gruppe stattdessen merken' })))
    expect(abrufe.slice(2)).toEqual(['/api/dz/rechner?z=2030-11&g=ueber-10', '/api/dz/rechner?z=2030-11&g=ueber-10'])
    expect(rein(zeile('autarkie').textContent)).toContain(`in der gemerkten Gruppe ${WENIGER}`)
    expect(text()).toContain('Gemerkt: alle · 14 Anlagen')
    // Lösen: keine graue Marke, kein weiterer Abruf.
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Vergleich lösen' })))
    expect(document.querySelector('[data-teil="median-gemerkt"]')).toBeNull()
    expect(screen.getByRole('button', { name: 'Gruppe merken und vergleichen' })).toBeInTheDocument()
    expect(abrufe).toHaveLength(4)
  })

  it('Eine gemerkte Gruppe aus der Adresse (verlinkbar): zweite Linie in den Jahresgängen', async () => {
    oeffnen('/anlage-wie-meine?m=g%3Dueber-10', (url) => (url.includes('g=ueber-10') ? verbreitert : vorgabe))
    expect(await screen.findByText(/^Gemerkt:/)).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/rechner', '/api/dz/rechner?g=ueber-10'])
    const legenden = Array.from(document.querySelectorAll('.leg')).map((l) => l.textContent)
    expect(legenden.filter((l) => l?.includes('gemerkte Gruppe'))).toHaveLength(3)
  })
})
