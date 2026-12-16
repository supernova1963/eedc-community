// Seite «Lage» an gestellten Antworten (frontend/src/dz/beispiele/gestellt-*.json: erfundene Zahlen, erfundener Stand
// März 2030 — keine Antwort des Bestands, Bau-Konzept §2 Regel 18): Vorgabe, Region, Region und Größe zugleich, «Gesamt».
// Dass die gestellten Dateien die Form der echten Antwort haben, prüft der Server
// (backend/tests/test_dz_lage.py::test_gestellte_beispiele_haben_die_form_der_antwort).
import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ROUTER_ZUKUNFT, Rahmen } from '../App'
import gesamt from '../beispiele/gestellt-lage-gesamt.json'
import region from '../beispiele/gestellt-lage-region.json'
import freieAuswahl from '../beispiele/gestellt-lage-region-und-groesse.json'
import vorgabe from '../beispiele/gestellt-lage-vorgabe.json'

type Antwort = { status: number; inhalt: unknown }
let antworten: Antwort[] = []
const abrufe: string[] = []

beforeEach(() => {
  abrufe.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    abrufe.push(url)
    const a = antworten.length > 1 ? antworten.shift()! : antworten[0]
    return new Response(JSON.stringify(a.inhalt), { status: a.status, headers: { 'Content-Type': 'application/json' } })
  }))
})
afterEach(() => vi.unstubAllGlobals())

function oeffnen(adresse: string, ...folge: Antwort[]) {
  antworten = folge
  render(
    <MemoryRouter initialEntries={[adresse]} future={ROUTER_ZUKUNFT}>
      <Rahmen />
    </MemoryRouter>,
  )
}

/** Seitentext mit gewöhnlichen Leerzeichen (vor Einheiten und in Tausendern stehen geschützte). */
const text = () => (document.body.textContent ?? '').replace(/[  ]/g, ' ')

/** Text einer Kennzeile (Bezeichnung, Wert, Zusätze) in der Reihenfolge des Dokuments. */
function zeile(name: string): string {
  const zeilen = Array.from(document.querySelectorAll('.stat')).filter((z) => (z.textContent ?? '').replace(/[  ]/g, ' ').startsWith(name))
  expect(zeilen).toHaveLength(1)
  return (zeilen[0].textContent ?? '').replace(/[  ]/g, ' ')
}

/** Die Summen-Kachel mit genau diesem Titel. */
function kachel(titel: string): Element {
  const k = Array.from(document.querySelectorAll('.k')).filter((e) => e.querySelector('.kl')?.textContent === titel)
  expect(k).toHaveLength(1)
  return k[0]
}

/** Texte aller Kennzeilen («überdurchschnittlich» im Fuß der Ausstattung zählt nicht); `ohneKurzkarten`: ohne die drei
 *  Kurzkarten (Schritt A4). */
const kennzeilen = (ohneKurzkarten = false) => Array.from(document.querySelectorAll('.stat'))
  .filter((z) => !ohneKurzkarten || !z.closest('.kurzkarten'))
  .map((z) => (z.textContent ?? '').replace(/[\u00a0\u202f]/g, ' '))

describe('Seite «Lage»', () => {
  it('Vorgabe: Summen-Kacheln, Monatszahl mit Autarkie und Eigenverbrauch, Durchschnitt-Zeilen, kein «Höchster Wert»', async () => {
    oeffnen('/', { status: 200, inhalt: vorgabe })
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    expect(text()).toContain('Ertrag je kWp im März 2030')
    expect(text()).toContain('79,9')
    expect(text()).toContain('Autarkie, Median')
    expect(text()).toContain('Eigenverbrauch, Median')
    // Der Durchschnitt als kleine Zeile unter dem Median, mit Vorjahr — aus `mittelwert`, nicht gerechnet.
    expect(kennzeilen()).toContain('Ertrag je kWp, Durchschnitt74,9März 2029: 69,1')
    expect(kennzeilen()).toContain('Autarkie, Durchschnitt38,7 %März 2029: 33,6 %')
    expect(kennzeilen()).toContain('Eigenverbrauch, Durchschnitt54,6 %März 2029: 49,5 %')
    expect(document.querySelectorAll('.stat.klein')).toHaveLength(3)
    expect(screen.getByRole('link', { name: /eedc Community/ })).toBeInTheDocument()
    expect(text()).not.toContain('Datenzentrum')
    expect(text()).toContain('Regionen 8')   // aus `kopf.regionen`
    expect(text()).toContain('Erzeugt im März 2030')
    expect(kachel('Speicher').querySelector('.kv')?.textContent).toBe('799,8kWh')   // Summe mit Median daneben
    expect(text()).not.toContain('Speicher, Median')
    expect(text()).not.toMatch(/Höchst/i)
    expect(text()).not.toContain('Die eigene Anlage zeigt eedc in der App.')
    expect(document.querySelector('.zeitraum-satz')).toBeNull()   // ein einzelner Monat: kein Satz zum Zeitraum
    // Meldestand aus der Gruppengröße (`filter.anlagen`), «vorläufig» aus dem Kopf
    expect(text()).toContain('Meldestand März 2030, vorläufig')
    expect(text()).toContain('60 von 100 Anlagen')
    expect(screen.getByRole('button', { name: 'März 2030' })).toHaveAttribute('aria-pressed', 'true')
    expect(abrufe).toEqual(['/api/dz/lage'])
  })

  it('Reihenfolge: in Autarkie und Eigenverbrauch steht der Wert des Zeitraums vor der Vorjahreszeile', async () => {
    oeffnen('/', { status: 200, inhalt: vorgabe })
    await screen.findByText('Installierte Leistung')
    expect(zeile('Autarkie, Median')).toBe('Autarkie, Median39,7 % · 60 AnlagenMärz 2029: 34,6 % · 50 Anlagen')
    expect(zeile('Autarkie, Durchschnitt')).toBe('Autarkie, Durchschnitt38,7 %März 2029: 33,6 %')
    expect(zeile('Eigenverbrauch, Median')).toBe('Eigenverbrauch, Median59,6 % · 60 AnlagenMärz 2029: 54,5 % · 50 Anlagen')
    // Gegenprobe: in der Zeile selbst steht der Wert vor dem Vorjahr, nicht nur irgendwo im Text.
    const autarkie = zeile('Autarkie, Median')
    expect(autarkie.indexOf('40,0')).toBeLessThan(autarkie.indexOf('März 2029'))
  })

  it('Region über «12 Monate»: Zeitraum-Satz ohne den vorläufigen Monat, «n von m Monaten», kein «übrige» ohne Zeile', async () => {
    oeffnen('/?z=12m&r=NW', { status: 200, inhalt: region })
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    expect(text()).toContain('12 Monate: März 2029 bis Februar 2030. Der März 2030 ist noch vorläufig und zählt hier noch nicht.')
    // Regel 20: über mehrere Monate das Mittel je Monat, ohne den Hinweis «mit jedem Monat»; Regel 21: Autarkie und
    // Eigenverbrauch auch über mehrere Monate, mit Vorjahr.
    expect(text()).toContain('Ertrag je kWp je Monat in 12 Monaten, März 2029 bis Februar 2030')
    expect(text()).toContain('Median der Anlagen, kWh je kWp und Monat')
    expect(text()).not.toContain('mit jedem Monat')
    expect(kennzeilen().join()).toContain('Ertrag je kWp, Durchschnitt78Die zwölf Monate davor: 73')
    expect(kennzeilen().join()).toContain('Autarkie, Median68,4 %')
    expect(kennzeilen().join()).toContain('Eigenverbrauch, Durchschnitt41,2 %Die zwölf Monate davor: 40,1 %')
    const speicher = kachel('Speicher')
    expect(speicher.querySelector('.kv')?.textContent).toBe('53,8kWh')
    expect((speicher.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')).toContain('6 Anlagen, Median 9,7 kWh')
    expect(text()).toContain('Wärme aus Wärmepumpen seit Mai 2029')
    expect(text()).toContain('10 von 12 Monaten')
    // Schritt A5b: jede Region hat ihre eigene Zeile; Texte zu «übrige» erscheinen nur, wenn die Antwort eine solche trägt.
    expect(text()).not.toContain('übrige')
    expect(text()).toContain('Saarland9302')   // Region mit zwei Anlagen in «Jahresertrag nach Region»
    expect(abrufe).toEqual(['/api/dz/lage?z=12m&r=NW'])
  })

  it('Gegenprobe Zeitraum-Satz: ohne ausgelassenen Monat nennt der Satz nur die Monate', async () => {
    const fertig = { ...region, filter: { ...region.filter, zeitraum: { ...region.filter.zeitraum, ohne_vorlaeufigen_monat: null } } }
    oeffnen('/?z=12m&r=NW', { status: 200, inhalt: fertig })
    await screen.findByText('Installierte Leistung')
    expect(text()).toContain('12 Monate: März 2029 bis Februar 2030.')
    expect(text()).not.toContain('vorläufig und zählt')
  })

  it('Speicher in «übrige»: die Summe trägt das Wort, der Median seine eigene Anlagenzahl', async () => {
    const rest = { ...region, summen: { ...region.summen, speicher_kwh: { wert: 150.0, n: 14, status: 'uebrige' } } }
    oeffnen('/?z=12m&r=NW', { status: 200, inhalt: rest })
    await screen.findByText('Installierte Leistung')
    const speicher = kachel('Speicher')
    expect(speicher.querySelector('.kv')?.textContent).toBe('150,0kWhübrige')
    expect((speicher.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')).toContain('14 Anlagen, Median 9,7 kWh · 6 Anlagen')
  })

  it('Gegenprobe Speicher: trägt die Antwort die Summe, ist sie die große Zahl und der Median steht im Fuß', async () => {
    oeffnen('/?z=gesamt', { status: 200, inhalt: gesamt })
    await screen.findByText('Installierte Leistung')
    const speicher = kachel('Speicher')
    expect(speicher.querySelector('.kv')?.textContent).toBe('799,8kWh')
    expect((speicher.textContent ?? '').replace(/[  ]/g, ' ')).toContain('Median 9,7 kWh')
  })

  it('Region und Größe zugleich: Summen-Kacheln, ein Band aus zwei Anlagen, ein Wert aus einer, eingeschränkte Listen', async () => {
    oeffnen('/?anlage=kennung-aus-altem-verweis&r=NW&g=7-10', { status: 200, inhalt: freieAuswahl })
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    // Schritt A5b: Summen auch bei Region und Größe zugleich.
    expect(kachel('Installierte Leistung').textContent?.replace(/[\u00a0\u202f]/g, ' ')).toContain('16,6kWp2 Anlagen')
    expect(text()).toContain('Erzeugt im März 2030')
    expect(text()).not.toMatch(/Höchst/i)
    // Band ab zwei Anlagen, ein Wert aus einer Anlage trägt seine Anlagenzahl, ohne Anlage «keine Anlage».
    expect(document.querySelectorAll('[data-teil="band"]').length).toBeGreaterThan(0)
    expect(zeile('Autarkie, Median')).toBe('Autarkie, Median44,7 % · 1 AnlageMärz 2029: 39,6 % · 1 Anlage')
    expect(zeile('März 2029, Median')).toBe('März 2029, Mediankeine Anlage')
    expect(text()).toContain('2 von 2 Anlagen')   // Meldestand: 2 gemeldet, Gruppe 2 (`filter.anlagen`)
    expect(screen.getByText('Die eigene Anlage zeigt eedc in der App.')).toBeInTheDocument()
    // Die Listen der Filterzeile sind die der Antwort (Regionen mit Anlagen in der gewählten Klasse).
    const regionen = Array.from(screen.getByRole('combobox', { name: 'Region' }).querySelectorAll('option')).map((o) => o.textContent)
    expect(regionen).toEqual(['Alle Regionen', 'Baden-Württemberg', 'Bayern', 'Hessen', 'Niedersachsen', 'Nordrhein-Westfalen', 'Saarland'])
    expect(text()).not.toContain('Keine Anlage mit dieser Auswahl')
    // Der Wert von `anlage` geht in keinen Abruf.
    expect(abrufe).toEqual(['/api/dz/lage?r=NW&g=7-10'])
    expect(abrufe.join()).not.toContain('anlage')
  })

  it('Speicher-Kachel ohne Wert: kein Fuß (kein «, Median …»); mit Wert der Fuß mit Median', async () => {
    const ohne = JSON.parse(JSON.stringify(freieAuswahl))
    ohne.summen.speicher_kwh = { status: 'unter_mindestgruppe' }
    ohne.summen.speicher_kwh_median = { status: 'unter_mindestgruppe' }
    oeffnen('/?r=NW&g=7-10', { status: 200, inhalt: ohne })
    await screen.findByText('Installierte Leistung')
    expect(kachel('Speicher').querySelector('.kn')).toBeNull()
    expect(kachel('Speicher').textContent).not.toContain(',')
  })

  it('Gegenprobe Speicher-Kachel: mit Wert steht der Fuß mit Anlagenzahl und Median', async () => {
    oeffnen('/?r=NW&g=7-10', { status: 200, inhalt: freieAuswahl })
    await screen.findByText('Installierte Leistung')
    expect(kachel('Speicher').querySelector('.kn')?.textContent?.replace(/[\u00a0\u202f]/g, ' ')).toContain('1 Anlage, Median')
  })

  it('Auswahl mit Anlagen, aber ohne Ertrag im Zeitraum: Hinweis «Keine Anlage dieser Auswahl hat Daten …»', async () => {
    const ohneDaten = JSON.parse(JSON.stringify(region))
    ohneDaten.monatszahl.ertrag_je_kwp.zeitraum = { status: 'unter_mindestgruppe' }
    oeffnen('/?z=12m&r=NW', { status: 200, inhalt: ohneDaten })
    expect(await screen.findByText('Keine Anlage dieser Auswahl hat Daten in 12 Monaten, März 2029 bis Februar 2030.')).toBeInTheDocument()
    expect(document.querySelector('.ohne-daten')).not.toBeNull()
  })

  it('Gegenprobe Hinweis ohne Daten: mit Ertrag im Zeitraum kein Hinweis', async () => {
    oeffnen('/?z=12m&r=NW', { status: 200, inhalt: region })
    await screen.findByText('Installierte Leistung')
    expect(document.querySelector('.ohne-daten')).toBeNull()
  })

  it('Gegenprobe Hinweis ohne Daten: eine Auswahl ohne Anlage zeigt nur «Keine Anlage mit dieser Auswahl»', async () => {
    const leer = JSON.parse(JSON.stringify(freieAuswahl))
    leer.filter.anlagen = { status: 'unter_mindestgruppe' }
    leer.monatszahl.ertrag_je_kwp.zeitraum = { status: 'unter_mindestgruppe' }
    oeffnen('/?r=NW&g=7-10', { status: 200, inhalt: leer })
    await screen.findByText('Keine Anlage mit dieser Auswahl.')
    expect(document.querySelector('.ohne-daten')).toBeNull()
  })

  it('Gegenprobe Hinweis ohne Daten bei «Gesamt»', async () => {
    oeffnen('/?z=gesamt', { status: 200, inhalt: gesamt })
    await screen.findByText('Installierte Leistung')
    expect(document.querySelector('.ohne-daten')).toBeNull()
  })

  it('Gegenprobe Listen: ohne Wahl nennt die Filterzeile jede Region der Antwort', async () => {
    oeffnen('/', { status: 200, inhalt: vorgabe })
    await screen.findByText('Installierte Leistung')
    const regionen = Array.from(screen.getByRole('combobox', { name: 'Region' }).querySelectorAll('option')).map((o) => o.textContent)
    expect(regionen).toContain('Bremen')
    expect(regionen).toHaveLength(vorgabe.filter.optionen.regionen.length + 1)
  })

  it('Kombination ohne Anlage (alter Verweis): «Keine Anlage mit dieser Auswahl», der Knopf setzt Region und Größe zurück', async () => {
    const leer = JSON.parse(JSON.stringify(freieAuswahl))
    leer.filter.anlagen = { status: 'unter_mindestgruppe' }
    oeffnen('/?r=NW&g=7-10&z=12m', { status: 200, inhalt: leer }, { status: 200, inhalt: vorgabe })
    expect(await screen.findByText('Keine Anlage mit dieser Auswahl.')).toBeInTheDocument()
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Region und Größe zurücksetzen' })))
    await screen.findByText('Installierte Leistung')
    expect(abrufe).toEqual(['/api/dz/lage?z=12m&r=NW&g=7-10', '/api/dz/lage?z=12m'])
    expect(text()).not.toContain('Keine Anlage mit dieser Auswahl')
  })

  it('Die Sätze folgen der Mindestgruppe der Antwort: bei drei «Weniger als 3 Anlagen …» und der alte Fuß', async () => {
    const drei = JSON.parse(JSON.stringify(freieAuswahl))
    drei.filter.anlagen = { status: 'unter_mindestgruppe' }
    drei.kopf.mindestgruppe = 3
    oeffnen('/?r=NW&g=7-10', { status: 200, inhalt: drei })
    expect(await screen.findByText('Weniger als 3 Anlagen mit dieser Auswahl.')).toBeInTheDocument()
    expect(zeile('März 2029, Median')).toBe('März 2029, Medianweniger als 3 Anlagen')
    expect(text()).toContain('Ein Monat mit weniger als 3 Anlagen bleibt eine Lücke in der Linie.')
    expect(text()).toContain('Jede gezeigte Zahl beruht auf mindestens 3 Anlagen.')
    // Gegenprobe bei eins: die neuen Sätze.
    expect(text()).not.toContain('manchmal ist es eine einzige')
  })

  it('Fuß und Lücken bei Mindestgruppe eins: «ohne Anlage», «manchmal ist es eine einzige»', async () => {
    oeffnen('/', { status: 200, inhalt: vorgabe })
    await screen.findByText('Installierte Leistung')
    expect(text()).toContain('Jede Zahl nennt, auf wie vielen Anlagen sie beruht — manchmal ist es eine einzige.')
    expect(text()).toContain('Ein Monat ohne Anlage bleibt eine Lücke in der Linie.')
    expect(text()).not.toContain('mindestens 1 Anlagen')
    expect(text()).not.toContain('weniger als 1')
  })

  it('«Gesamt»: Ertrag je kWp je Monat, Autarkie und Eigenverbrauch je Anlage (Regel 20/21), ohne Vorjahr', async () => {
    oeffnen('/?z=gesamt', { status: 200, inhalt: gesamt })
    expect(await screen.findByText('Ertrag je kWp je Monat über die ganze Zeit')).toBeInTheDocument()
    expect(document.querySelector('.hero')?.textContent).toBe('82kWh/kWp')
    expect(kennzeilen().join()).toContain('Autarkie, Median71,5 %')
    expect(kennzeilen().join()).toContain('Eigenverbrauch, Median36,2 %')
    // Ein Vorjahr gibt es bei «Gesamt» nicht: keine Vorjahreszeile, kein «Die zwölf Monate davor».
    expect(text()).not.toContain('Die zwölf Monate davor')
    expect(text()).not.toContain('Den Ertrag je kWp und Jahr zeigt')
    // Summen über mehrere Monate: erster gezählter Monat und «n von m Monaten» aus der Antwort
    expect(text()).toContain('Erzeugt seit Januar 2027')
    expect(text()).toContain('39 von 41 Monaten')
    expect(screen.getByRole('button', { name: 'Gesamt' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('422: der Satz des Servers und «Filter zurücksetzen»; danach ohne Filter, fremde Parameter bleiben', async () => {
    const satz = 'Unbekannte Region «ZZ» — erlaubt sind die gezeigten Regionen und «uebrige».'
    oeffnen('/?r=ZZ&z=12m&anlage=x', { status: 422, inhalt: { detail: satz } }, { status: 200, inhalt: vorgabe })
    expect(await screen.findByText(satz)).toBeInTheDocument()
    expect(text()).not.toContain('Installierte Leistung')
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Filter zurücksetzen' })))
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/lage?z=12m&r=ZZ', '/api/dz/lage'])
    expect(screen.getByText('Die eigene Anlage zeigt eedc in der App.')).toBeInTheDocument()
  })

  it('Gegenprobe: eine andere Adresse zeigt «Diese Seite gibt es nicht», nicht still die Lage', async () => {
    oeffnen('/kosten', { status: 200, inhalt: vorgabe })
    expect(await screen.findByText('Diese Seite gibt es nicht')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Zur Lage der Community' })).toBeInTheDocument()
    expect(abrufe).toEqual([])
  })
})
