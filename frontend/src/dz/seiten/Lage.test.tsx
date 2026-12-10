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

const SUMMEN_SATZ = 'Summen gibt es für die ganze Community oder ein Bundesland.'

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

/** Texte aller Kennzeilen (dort stand «Durchschnitt»; «überdurchschnittlich» im Fuß der Ausstattung zählt nicht). */
const kennzeilen = () => Array.from(document.querySelectorAll('.stat')).map((z) => z.textContent ?? '').join(' | ')

describe('Seite «Lage»', () => {
  it('Vorgabe: Summen-Kacheln, Monatszahl mit Autarkie und Eigenverbrauch, kein «Durchschnitt», kein «Höchster Wert»', async () => {
    oeffnen('/', { status: 200, inhalt: vorgabe })
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    expect(text()).toContain('Ertrag je kWp im März 2030')
    expect(text()).toContain('80,0')
    expect(text()).toContain('Autarkie, Median')
    expect(text()).toContain('Eigenverbrauch, Median')
    expect(kennzeilen()).not.toContain('Durchschnitt')
    expect(text()).toContain('Erzeugt im März 2030')
    expect(kachel('Speicher').querySelector('.kv')?.textContent).toBe('800,0kWh')   // Summe mit Median daneben
    expect(text()).not.toContain('Speicher, Median')
    expect(text()).not.toContain(SUMMEN_SATZ)
    expect(text()).not.toMatch(/Höchst/i)
    expect(text()).not.toContain('Die eigene Anlage zeigt eedc in der App.')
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
    expect(zeile('Eigenverbrauch, Median')).toBe('Eigenverbrauch, Median60,0 % · 60 AnlagenMärz 2029: 55,0 % · 50 Anlagen')
    // Gegenprobe: in der Zeile selbst steht der Wert vor dem Vorjahr, nicht nur irgendwo im Text.
    const autarkie = zeile('Autarkie, Median')
    expect(autarkie.indexOf('40,0')).toBeLessThan(autarkie.indexOf('März 2029'))
  })

  it('Region: Summen mit «übrige» und «n von m Monaten»; Speicher-Summe aus dem Rest, Median mit eigener Anlagenzahl', async () => {
    oeffnen('/?z=2030&r=NW', { status: 200, inhalt: region })
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    expect(kennzeilen()).not.toContain('Durchschnitt')
    expect(text()).not.toContain(SUMMEN_SATZ)
    const speicher = kachel('Speicher')
    expect(speicher.querySelector('.kv')?.textContent).toBe('150,0kWhübrige')
    expect((speicher.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')).toContain('14 Anlagen, Median 10,0 kWh · 6 Anlagen')
    expect(text()).toContain('Wärme aus Wärmepumpen seit Februar 2030')
    expect(text()).toContain('2 von 3 Monaten')
    expect(text()).toContain('15 von 20 Anlagen')   // Meldestand: 15 gemeldet, Region 20 (`filter.anlagen`)
    expect(abrufe).toEqual(['/api/dz/lage?z=2030&r=NW'])
  })

  it('Speicher ohne Summe (die Reihe erreicht acht nicht): der Median ist die große Zahl', async () => {
    const ohneSumme = { ...region, summen: { ...region.summen, speicher_kwh: { status: 'unter_mindestgruppe' } } }
    oeffnen('/?z=2030&r=NW', { status: 200, inhalt: ohneSumme })
    await screen.findByText('Installierte Leistung')
    const speicher = kachel('Speicher, Median')
    expect(speicher.querySelector('.kv')?.textContent).toBe('10,0kWh')
    expect((speicher.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')).toContain('6 Anlagen')
    expect(speicher.textContent).not.toContain('weniger als')
  })

  it('Gegenprobe Speicher: trägt die Antwort die Summe, ist sie die große Zahl und der Median steht im Fuß', async () => {
    oeffnen('/?z=gesamt', { status: 200, inhalt: gesamt })
    await screen.findByText('Installierte Leistung')
    const speicher = kachel('Speicher')
    expect(speicher.querySelector('.kv')?.textContent).toBe('800,0kWh')
    expect((speicher.textContent ?? '').replace(/[  ]/g, ' ')).toContain('Median 10,0 kWh')
  })

  it('Region und Größe zugleich: keine Summen-Kacheln, der Summen-Satz; Abstandsregel und Gruppe ohne Quartile', async () => {
    oeffnen('/?anlage=kennung-aus-altem-verweis&r=NW&g=7-10', { status: 200, inhalt: freieAuswahl })
    expect(await screen.findByText(SUMMEN_SATZ)).toBeInTheDocument()
    expect(text()).not.toContain('Installierte Leistung')
    expect(text()).not.toContain('Erzeugt im')
    expect(kennzeilen()).not.toContain('Durchschnitt')
    expect(text()).not.toMatch(/Höchst/i)
    // Vorjahr verborgen (unter_mindestgruppe nach der Abstandsregel), vier Anlagen ohne Spanne
    expect(zeile('März 2029, Median')).toBe('März 2029, Medianweniger als 3 Anlagen')
    expect(text()).toContain('Die Spanne zeigt die Seite ab 5 Anlagen')
    expect(document.querySelector('[data-teil="band"]')).toBeNull()
    expect(text()).toContain('6 von 8 Anlagen')   // Meldestand: 6 gemeldet, Gruppe 8 (`filter.anlagen`)
    expect(screen.getByText('Die eigene Anlage zeigt eedc in der App.')).toBeInTheDocument()
    // Der Wert von `anlage` geht in keinen Abruf.
    expect(abrufe).toEqual(['/api/dz/lage?r=NW&g=7-10'])
    expect(abrufe.join()).not.toContain('anlage')
  })

  it('Gegenprobe Summen-Satz: nur Größe gewählt — derselbe Satz; ohne Größe nicht', async () => {
    const nurGroesse = { ...freieAuswahl, filter: { ...freieAuswahl.filter, r: null } }
    oeffnen('/?g=7-10', { status: 200, inhalt: nurGroesse })
    expect(await screen.findByText(SUMMEN_SATZ)).toBeInTheDocument()
    expect(text()).toContain('Mit gewählter Größe zeigt die Seite Mediane und Anlagenzahlen.')
  })

  it('«Gesamt»: Verweis auf «Jahresertrag nach Region» statt der Monatszahl, ohne Autarkie und Eigenverbrauch', async () => {
    oeffnen('/?z=gesamt', { status: 200, inhalt: gesamt })
    expect(await screen.findByText('Den Ertrag je kWp und Jahr zeigt «Jahresertrag nach Region» →')).toBeInTheDocument()
    expect(text()).not.toContain('Autarkie')
    expect(text()).not.toContain('Eigenverbrauch')
    expect(kennzeilen()).not.toContain('Durchschnitt')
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
    oeffnen('/photovoltaik', { status: 200, inhalt: vorgabe })
    expect(await screen.findByText('Diese Seite gibt es nicht')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Zur Lage der Community' })).toBeInTheDocument()
    expect(abrufe).toEqual([])
  })
})
