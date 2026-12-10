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

const SUMMEN_SATZ = 'Summen gibt es für die ganze Community, ein Bundesland oder eine Größenklasse.'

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
    expect(text()).toContain('80,0')
    expect(text()).toContain('Autarkie, Median')
    expect(text()).toContain('Eigenverbrauch, Median')
    // Der Durchschnitt als kleine Zeile unter dem Median, mit Vorjahr — aus `mittelwert`, nicht gerechnet.
    expect(kennzeilen()).toContain('Ertrag je kWp, Durchschnitt75,0März 2029: 70,0')
    expect(kennzeilen()).toContain('Autarkie, Durchschnitt39,0 %März 2029: 34,0 %')
    expect(kennzeilen()).toContain('Eigenverbrauch, Durchschnitt55,0 %März 2029: 50,0 %')
    expect(document.querySelectorAll('.stat.klein')).toHaveLength(3)
    expect(screen.getByRole('link', { name: /eedc Community/ })).toBeInTheDocument()
    expect(text()).not.toContain('Datenzentrum')
    expect(text()).toContain('Regionen 8')   // aus `kopf.regionen`
    expect(text()).toContain('Erzeugt im März 2030')
    expect(kachel('Speicher').querySelector('.kv')?.textContent).toBe('800,0kWh')   // Summe mit Median daneben
    expect(text()).not.toContain('Speicher, Median')
    expect(text()).not.toContain(SUMMEN_SATZ)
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
    expect(zeile('Autarkie, Median')).toBe('Autarkie, Median40,0 % · 60 AnlagenMärz 2029: 35,0 % · 50 Anlagen')
    expect(zeile('Autarkie, Durchschnitt')).toBe('Autarkie, Durchschnitt39,0 %März 2029: 34,0 %')
    expect(zeile('Eigenverbrauch, Median')).toBe('Eigenverbrauch, Median60,0 % · 60 AnlagenMärz 2029: 55,0 % · 50 Anlagen')
    // Gegenprobe: in der Zeile selbst steht der Wert vor dem Vorjahr, nicht nur irgendwo im Text.
    const autarkie = zeile('Autarkie, Median')
    expect(autarkie.indexOf('40,0')).toBeLessThan(autarkie.indexOf('März 2029'))
  })

  it('Region über «12 Monate»: Zeitraum-Satz ohne den vorläufigen Monat, Summen mit «übrige» und «n von m Monaten»', async () => {
    oeffnen('/?z=12m&r=NW', { status: 200, inhalt: region })
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    expect(text()).toContain('12 Monate: März 2029 bis Februar 2030. Der März 2030 ist noch vorläufig und zählt hier noch nicht.')
    expect(text()).toContain('Ertrag je kWp in 12 Monaten, März 2029 bis Februar 2030')
    expect(kennzeilen().join()).toContain('Ertrag je kWp, Durchschnitt930Die zwölf Monate davor: 880')
    expect(text()).not.toContain(SUMMEN_SATZ)
    const speicher = kachel('Speicher')
    expect(speicher.querySelector('.kv')?.textContent).toBe('54,0kWh')
    expect((speicher.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')).toContain('6 Anlagen, Median 10,0 kWh')
    expect(text()).toContain('Wärme aus Wärmepumpen seit Mai 2029')
    expect(text()).toContain('10 von 12 Monaten')
    expect(text()).toContain('übrige')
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
    expect((speicher.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')).toContain('14 Anlagen, Median 10,0 kWh · 6 Anlagen')
  })

  it('Gegenprobe Speicher: trägt die Antwort die Summe, ist sie die große Zahl und der Median steht im Fuß', async () => {
    oeffnen('/?z=gesamt', { status: 200, inhalt: gesamt })
    await screen.findByText('Installierte Leistung')
    const speicher = kachel('Speicher')
    expect(speicher.querySelector('.kv')?.textContent).toBe('800,0kWh')
    expect((speicher.textContent ?? '').replace(/[  ]/g, ' ')).toContain('Median 10,0 kWh')
  })

  it('Region und Größe zugleich: keine Summen-Kacheln, der Summen-Satz; Gruppe ohne Quartile', async () => {
    oeffnen('/?anlage=kennung-aus-altem-verweis&r=NW&g=7-10', { status: 200, inhalt: freieAuswahl })
    expect(await screen.findByText(SUMMEN_SATZ)).toBeInTheDocument()
    expect(text()).toContain('Mit Region und Größe zugleich zeigt die Seite Mediane, Durchschnitte und Anlagenzahlen.')
    expect(text()).not.toContain('Installierte Leistung')
    expect(text()).not.toContain('Erzeugt im')
    expect(text()).not.toMatch(/Höchst/i)
    // Vorjahr verborgen (weniger als drei Anlagen) — auch sein Durchschnitt; vier Anlagen ohne Spanne
    expect(zeile('Ertrag je kWp, Durchschnitt')).toBe('Ertrag je kWp, Durchschnitt80,0März 2029: weniger als 3 Anlagen')
    expect(zeile('März 2029, Median')).toBe('März 2029, Medianweniger als 3 Anlagen')
    expect(text()).toContain('Die Spanne zeigt die Seite ab 5 Anlagen')
    expect(document.querySelector('[data-teil="band"]')).toBeNull()
    expect(text()).toContain('6 von 8 Anlagen')   // Meldestand: 6 gemeldet, Gruppe 8 (`filter.anlagen`)
    expect(screen.getByText('Die eigene Anlage zeigt eedc in der App.')).toBeInTheDocument()
    // Der Wert von `anlage` geht in keinen Abruf.
    expect(abrufe).toEqual(['/api/dz/lage?r=NW&g=7-10'])
    expect(abrufe.join()).not.toContain('anlage')
  })

  it('Gegenprobe Summen-Satz: nur Größe gewählt — Summen-Kacheln, kein Satz', async () => {
    const nurGroesse = { ...vorgabe, filter: { ...vorgabe.filter, g: '7-10' } }
    oeffnen('/?g=7-10', { status: 200, inhalt: nurGroesse })
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    expect(text()).not.toContain(SUMMEN_SATZ)
  })

  it('«Gesamt»: Verweis auf «Jahresertrag nach Region» statt der Monatszahl, ohne Autarkie und Eigenverbrauch', async () => {
    oeffnen('/?z=gesamt', { status: 200, inhalt: gesamt })
    expect(await screen.findByText('Den Ertrag je kWp und Jahr zeigt «Jahresertrag nach Region» →')).toBeInTheDocument()
    expect(text()).not.toContain('Autarkie')
    expect(text()).not.toContain('Eigenverbrauch')
    expect(kennzeilen(true).join()).not.toContain('Durchschnitt')   // ohne Monatszahl keine Durchschnitt-Zeile (außer den Kurzkarten)
    expect(document.querySelector('.hero')).toBeNull()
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
