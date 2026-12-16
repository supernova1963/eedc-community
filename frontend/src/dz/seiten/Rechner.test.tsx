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
import type { RechnerAntwort, Zeitraum } from '../typen'
import { wenigerAls } from '../wert'
import { ertragSkala } from './Rechner'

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
/** Eine Kopie der gestellten Antwort, in der jeder Wert wählbar ist (für Klicks auf beliebige Knöpfe). */
function alleWaehlbar(a: unknown): RechnerAntwort {
  const x = JSON.parse(JSON.stringify(a)) as RechnerAntwort
  for (const m of x.filter.optionen.merkmale) for (const w of m.werte) w.waehlbar = true
  return x
}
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
    // Restfall (Schritt A6): die große Zahl «0» (bei Mindestgruppe eins) und für wen die Werte unten gelten.
    const gruppe = screen.getByRole('heading', { name: 'Vergleichsgruppe' }).closest('section')!
    expect(rein(gruppe.querySelector('.hero')?.textContent)).toBe('0')
    expect(text()).toContain('0Anlagen mit genau diesen Merkmalen und Daten im November 2030')
    expect(text()).toContain('Die Werte unten gelten für: bis 10 kWp (ohne Region, Wärmepumpe) — 9 Anlagen, davon 5 mit Daten im '
      + 'November 2030.')
    expect(text()).toContain('Grau ist, wozu es mit der übrigen Auswahl keine Anlage mit Daten im Zeitraum gibt.')
    expect(text()).not.toContain('lässt die Seite Merkmale weg')
    expect(text()).not.toContain('zusammengelegt')
    // Nicht wählbare Werte: grau, nicht klickbar, mit Satz; der gewählte Wert und «egal» bleiben klickbar.
    const bayern = within(merkmal('r')).getByRole('button', { name: /^Bayern/ })
    expect(bayern).toBeDisabled()
    expect(bayern).toHaveClass('grau')
    expect(bayern).toHaveAttribute('title', 'Keine Anlage mit dieser Auswahl und Daten im Zeitraum')
    expect(bayern).toHaveAccessibleName('Bayern: Keine Anlage mit dieser Auswahl und Daten im Zeitraum')
    expect(within(merkmal('r')).getByRole('button', { name: 'egal' })).toBeEnabled()
    expect(within(merkmal('r')).getByRole('button', { name: 'Hessen' })).toBeEnabled()   // gewählt (auch nicht wählbar)
    expect(within(merkmal('wp')).getByRole('button', { name: 'ohne' })).toBeEnabled()
    expect(within(merkmal('a')).getByRole('button', { name: /^Süd/ })).toBeDisabled()
    expect(merkmal('g').querySelectorAll('button:disabled')).toHaveLength(1)
    // Gegenprobe: ein wählbarer Wert ist klickbar und ohne Satz.
    expect(within(merkmal('g')).getByRole('button', { name: 'bis 10' })).not.toHaveAttribute('title')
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
    expect(text()).toContain('Die Werte unten gelten für: alle — 14 Anlagen, davon 5 mit Daten im November 2030.')
    expect(merkmal('g').textContent).toContain('verbreitert auf alle')
    expect(within(merkmal('g')).getByRole('button', { name: 'über 10' })).toHaveAttribute('aria-pressed', 'true')
    expect(rein(zeile('autarkie').textContent)).toContain(WENIGER)
    expect(rein(zeile('eigenverbrauch').textContent)).toContain(WENIGER)
    expect(zeilen()).not.toContain('wp-arbeitszahl')
    expect(zeilen()).not.toContain('wallbox-sonne')
    expect(zeilen()).toContain('wp-anteil')
  })

  it('«12 Monate»: Autarkie und Eigenverbrauch mit Wert (Regel 21); Ertrag je kWp je Monat; «davon» nur bei anderer Zahl', async () => {
    oeffnen('/anlage-wie-meine?z=12m', () => zwoelf)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(rein(zeile('autarkie').textContent)).toContain('64,5')
    expect(rein(zeile('eigenverbrauch').textContent)).toContain('42,0')
    expect(text()).not.toContain('nur für einen einzelnen Monat')
    // Schritt A5b: eine Gruppe aus einer Anlage mit Daten (Berlin) bleibt stehen; die Seite sagt es, die Zahl aus der Antwort.
    // Regel 20: «davon x mit Daten im Zeitraum» entfällt, wenn die Zahl der Gruppe gleich ist (hier 1 von 1).
    expect(text()).not.toContain('mit Daten in jedem Monat')
    expect(text()).not.toContain('davon 1 mit Daten')
    expect(text()).toContain('Die Vergleichsgruppe ist eine einzelne Anlage.')
    expect(text()).not.toContain('Genug Anlagen für alle gewählten Merkmale.')
    expect(rein(zeile('ertrag').textContent)).toContain('Ertrag je kWp je Monat in 12 Monaten')
    expect(rein(zeile('ertrag').textContent)).toContain('kWh je kWp und Monat')
    expect(rein(zeile('ertrag').textContent)).not.toContain('mit jedem Monat')
    expect(rein(zeile('ertrag').textContent)).toContain('Durchschnitt 10 · 1 Anlage')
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

  it('Die Sätze folgen der Mindestgruppe der Antwort: bei drei «weniger als 3» statt «0» im Restfall', async () => {
    const drei = JSON.parse(JSON.stringify(erweitert))
    drei.kopf.mindestgruppe = 3
    oeffnen('/anlage-wie-meine?g=bis-10&r=HE&wp=nein&z=2030-11', () => drei)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    const gruppe = screen.getByRole('heading', { name: 'Vergleichsgruppe' }).closest('section')!
    expect(rein(gruppe.querySelector('.hero')?.textContent)).toBe('weniger als 3')
    expect(text()).toContain('weniger als 3Anlagen mit genau diesen Merkmalen und Daten im November 2030')
    expect(text()).toContain('Grau ist, wozu es mit der übrigen Auswahl weniger als 3 Anlagen mit Daten im Zeitraum gibt.')
    expect(within(merkmal('r')).getByRole('button', { name: /^Bayern/ }))
      .toHaveAttribute('title', 'Weniger als 3 Anlagen mit dieser Auswahl und Daten im Zeitraum')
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
    oeffnen('/anlage-wie-meine?r=NW', () => alleWaehlbar(vorgabe))
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    await act(async () => fireEvent.click(within(merkmal('wp')).getByRole('button', { name: 'mit' })))
    await act(async () => fireEvent.click(within(merkmal('g')).getByRole('button', { name: 'über 10' })))
    await act(async () => fireEvent.click(within(merkmal('r')).getByRole('button', { name: 'egal' })))
    expect(abrufe).toEqual(['/api/dz/rechner?r=NW', '/api/dz/rechner?r=NW&wp=ja', '/api/dz/rechner?g=ueber-10&r=NW&wp=ja',
      '/api/dz/rechner?g=ueber-10&wp=ja'])
  })

  it('«merken» schreibt `m`, löst die zweite Anfrage aus und zeigt die graue Marke; «lösen» entfernt `m` — keine Differenz', async () => {
    oeffnen('/anlage-wie-meine?z=2030-11', (url) => (url.includes('g=ueber-10') ? alleWaehlbar(verbreitert) : alleWaehlbar(vorgabe)))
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
  it('«Gesamt»: Werte je Anlage wie jeder Zeitraum mit mehreren Monaten (Regel 20); «davon x mit Daten im Zeitraum»', async () => {
    const gesamt = JSON.parse(JSON.stringify(erweitert))
    gesamt.filter.z = 'gesamt'
    gesamt.filter.zeitraum = { ...gesamt.filter.zeitraum, wert: 'gesamt', art: 'gesamt', von: '2027-01', bis: '2030-11', monate: 47 }
    gesamt.gruppe.mit_daten = { wert: 7, n: 7, status: 'ok' }
    // Über mehrere Monate trägt die Antwort den Ertrag je kWp als Mittel je Monat ohne Nachkommastelle (Form wie «12 Monate»).
    gesamt.leistung.ertrag_je_kwp = JSON.parse(JSON.stringify(zwoelf.leistung.ertrag_je_kwp))
    oeffnen('/anlage-wie-meine?g=bis-10&r=HE&wp=nein&z=gesamt', () => gesamt)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(within(merkmal('r')).getByRole('button', { name: /^Bayern/ }))
      .toHaveAttribute('title', 'Keine Anlage mit dieser Auswahl')
    expect(text()).toContain('Grau ist, wozu es mit der übrigen Auswahl keine Anlage gibt.')
    expect(text()).toContain('0Anlagen mit genau diesen Merkmalen und Daten im ZeitraumDie Werte unten gelten für: bis 10 kWp (ohne Region, Wärmepumpe) — 9 Anlagen, davon 7 mit Daten im Zeitraum.')
    expect(rein(zeile('ertrag').textContent)).toContain('Ertrag je kWp je Monat über die ganze Zeit')
  })

  it('Skala «Ertrag je kWp»: ein Monat in drei Stufen nach der Jahreszeit, mehrere Monate 0 bis 150 (Mittel je Monat)', async () => {
    const zr = (art: Zeitraum['art'], von: string | null, monate: number): Zeitraum =>
      ({ wert: von ?? art, art, von, bis: von, monate, ohne_vorlaeufigen_monat: null })
    const stufe = (monat: string) => ertragSkala(zr('monat', `2030-${monat}`, 1))
    expect(['11', '12', '01', '02'].map(stufe)).toEqual(Array(4).fill([0, 75]))
    expect(['03', '09', '10'].map(stufe)).toEqual(Array(3).fill([0, 150]))
    expect(['04', '05', '06', '07', '08'].map(stufe)).toEqual(Array(5).fill([0, 200]))
    // Regel 20: über mehrere Monate das Mittel je Monat — dieselbe Spanne für «12 Monate», ein Jahr und «Gesamt».
    expect(ertragSkala(zr('12m', '2029-12', 12))).toEqual([0, 150])
    expect(ertragSkala(zr('jahr', '2029-01', 12))).toEqual([0, 150])
    expect(ertragSkala(zr('jahr', '2030-01', 10))).toEqual([0, 150])
    expect(ertragSkala(zr('gesamt', '2027-01', 47))).toEqual([0, 150])
    oeffnen('/anlage-wie-meine', () => vorgabe)   // November
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(rein(zeile('ertrag').querySelector('.xax')?.textContent)).toBe('0 kWh/kWp75 kWh/kWp')
  })

  it('Skala bei «12 Monate»: 0 bis 150 für den Ertrag je Monat, der Jahresertrag 500 bis 1 300', async () => {
    oeffnen('/anlage-wie-meine?z=12m', () => zwoelf)
    expect(await screen.findByText('Vergleichsgruppe')).toBeInTheDocument()
    expect(rein(zeile('ertrag').querySelector('.xax')?.textContent)).toBe('0 kWh/kWp150 kWh/kWp')
    expect(rein(zeile('jahresertrag').querySelector('.xax')?.textContent)).toBe('500 kWh/kWp1 300 kWh/kWp')
  })

  it('Anteil-Zeile eines gewählten Merkmals entfällt, wenn die Antwort sie nicht trägt — auch für die gemerkte Gruppe', async () => {
    const gewaehlt = JSON.parse(JSON.stringify(vorgabe))
    delete gewaehlt.leistung.speicher.anteil
    delete gewaehlt.leistung.waermepumpe.anteil
    delete gewaehlt.leistung.emobilitaet.anteil_eauto
    oeffnen('/anlage-wie-meine?z=2030-11&sp=alle&wp=ja&ea=ja&m=g%3Dbis-10',
      (url) => (url.includes('sp=alle') ? gewaehlt : vorgabe))
    expect(await screen.findByText(/^Gemerkt:/)).toBeInTheDocument()
    expect(zeilen()).not.toContain('speicher-anteil')
    expect(zeilen()).not.toContain('wp-anteil')
    expect(zeilen()).not.toContain('eauto-anteil')
    // Gegenprobe: die übrigen Zeilen der Bauteile bleiben, auch «Anlagen mit Wallbox».
    expect(zeilen()).toEqual(expect.arrayContaining(['speicher-kapazitaet', 'wp-arbeitszahl', 'wallbox-anteil', 'eauto-verbrauch']))
  })
})
