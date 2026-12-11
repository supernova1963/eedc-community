// Seiten «Photovoltaik» und «Balkonkraftwerk» an gestellten Antworten (frontend/src/dz/beispiele/gestellt-*.json:
// erfundene Zahlen, erfundener Stand März 2030 — keine Antwort des Bestands, Bau-Konzept §2 Regel 18). Dass die gestellten
// Dateien die Form der echten Antwort haben, prüft der Server (backend/tests/test_dz_lage.py).
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ROUTER_ZUKUNFT, Rahmen } from '../App'
import bkwKlasse from '../beispiele/gestellt-balkonkraftwerk-klasse.json'
import bkwVerborgen from '../beispiele/gestellt-balkonkraftwerk-verborgen.json'
import bkwVorgabe from '../beispiele/gestellt-balkonkraftwerk-vorgabe.json'
import lageVorgabe from '../beispiele/gestellt-lage-vorgabe.json'
import pvRegion from '../beispiele/gestellt-photovoltaik-region.json'
import pvVerborgen from '../beispiele/gestellt-photovoltaik-verborgen.json'
import pvVorgabe from '../beispiele/gestellt-photovoltaik-vorgabe.json'
import spKlasse from '../beispiele/gestellt-speicher-klasse.json'
import wetterVorgabe from '../beispiele/gestellt-wetter-vorgabe.json'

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

/** Seitentext mit gewöhnlichen Leerzeichen (vor Einheiten und in Tausendern stehen geschützte). */
const text = () => (document.body.textContent ?? '').replace(/[  ]/g, ' ')
const flaeche = (titel: string) => screen.getByRole('heading', { name: titel }).closest('section') as HTMLElement
const titelDerFlaechen = () => Array.from(document.querySelectorAll('h2.pt')).map((h) => h.textContent)

describe('Seite «Photovoltaik»', () => {
  it('Vorgabe: jede Fläche, Durchschnitt unter dem Median, keine größte Anlage, Kopf und Regionen aus der Antwort', async () => {
    oeffnen('/photovoltaik', () => pvVorgabe)
    expect(await screen.findByText('Jahresertrag, Median')).toBeInTheDocument()
    expect(titelDerFlaechen()).toEqual([
      'Verteilung des Jahresertrags', 'Jahresertrag nach Ausrichtung', 'Ertrag gegen langjähriges Soll', 'Sonnenjahr 2030',
      'Anlagengröße', 'Jahresertrag nach Jahr der Inbetriebnahme',
    ])
    expect(text()).toContain('Durchschnitt 930 · 90 Anlagen')       // Kachel Jahresertrag
    expect(text()).toContain('Durchschnitt 11,9 · 100 Anlagen')     // Kachel Anlagengröße
    expect(text()).toContain('häufigste Ausrichtung Süd · 40 Anlagen')
    expect(text()).toContain('Bester Monat 2030')
    expect(text()).not.toMatch(/Größte|Höchst|kleinste/i)
    expect(text()).not.toContain('Tageskalender')
    expect(screen.getByRole('link', { name: /eedc Community/ })).toBeInTheDocument()
    expect(text()).toContain('Regionen 8')
    // Ausrichtung: nur Zeilen mit Wert, absteigend nach Median; der Satz zu den fehlenden.
    const ausrichtung = flaeche('Jahresertrag nach Ausrichtung')
    expect(Array.from(ausrichtung.querySelectorAll('.hrow .nm')).map((n) => n.textContent)).toEqual(
      ['Süd', 'Süd-West', 'Süd-Ost', 'Ost', 'West', 'Gemischt', 'Ost-West', 'Nord'])   // Nord: eine Anlage, Ost: zwei
    expect(within(ausrichtung).getByText('Ausrichtungen ohne Anlage fehlen.')).toBeInTheDocument()
    // Monatsraster: Feld je Monat, leere Felder, vorläufiger Monat gekennzeichnet, sieben Stufen.
    const raster = flaeche('Ertrag gegen langjähriges Soll')
    expect(raster.querySelectorAll('.hc')).toHaveLength(48)
    expect(raster.querySelector('[data-monat="2027-01"]')?.className).toContain('leer')
    expect(raster.querySelector('[data-monat="2030-03"]')?.className).toContain('vorlaeufig')
    expect(raster.querySelector('[data-monat="2028-06"]')?.className).toContain('s4')   // 110 % → Stufe «bis 110»
    expect(raster.querySelectorAll('.ramp i')).toHaveLength(7)
    expect(abrufe).toEqual(['/api/dz/photovoltaik'])
  })

  it('Einzahl: «Davon hochgerechnet» mit einer Anlage sagt «1 Anlage», mit mehreren «Anlagen»', async () => {
    const eine = JSON.parse(JSON.stringify(pvVorgabe))
    eine.kennzahlen.jahresertrag.davon_hochgerechnet = { wert: 1, n: 1, status: 'ok' }
    oeffnen('/photovoltaik', () => eine)
    expect(await screen.findByText('Jahresertrag, Median')).toBeInTheDocument()
    const kachel = screen.getByText('Davon hochgerechnet').closest('.k')!
    expect(kachel.querySelector('.kv')?.textContent).toBe('1Anlage')
  })

  it('Gegenprobe Einzahl: mehrere hochgerechnete Anlagen tragen «Anlagen»', async () => {
    const drei = JSON.parse(JSON.stringify(pvVorgabe))
    drei.kennzahlen.jahresertrag.davon_hochgerechnet = { wert: 3, n: 3, status: 'ok' }
    oeffnen('/photovoltaik', () => drei)
    expect(await screen.findByText('Jahresertrag, Median')).toBeInTheDocument()
    expect(screen.getByText('Davon hochgerechnet').closest('.k')!.querySelector('.kv')?.textContent).toBe('3Anlagen')
  })

  it('Region über «12 Monate»: Zeitraum-Satz ohne den vorläufigen Monat, Säulen der Region', async () => {
    oeffnen('/photovoltaik?z=12m&r=NW&b=bis-800', () => pvRegion)
    expect(await screen.findByText('Jahresertrag, Median')).toBeInTheDocument()
    expect(text()).toContain('12 Monate: März 2029 bis Februar 2030. Der März 2030 ist noch vorläufig und zählt hier noch nicht.')
    expect(text()).toContain('Zahl der Anlagen je Klasse, kWp — Nordrhein-Westfalen')
    expect(document.querySelectorAll('[data-markiert="ja"]')).toHaveLength(0)
    // Jede Seite sendet nur ihre eigenen Filter: `b` bleibt in der Adresse, geht aber nicht in den Abruf.
    expect(abrufe).toEqual(['/api/dz/photovoltaik?z=12m&r=NW'])
  })

  it('Kombination ohne Anlage: «keine Anlage», «Keine Anlage mit dieser Auswahl», markierte Säule, eingeschränkte Listen', async () => {
    oeffnen('/photovoltaik?r=SL&g=ueber-25', () => pvVerborgen)
    expect(await screen.findByText('Jahresertrag, Median')).toBeInTheDocument()
    expect(screen.getByText('Keine Anlage mit dieser Auswahl.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Region und Größe zurücksetzen' })).toBeInTheDocument()
    const groesse = flaeche('Anlagengröße')
    // Feste Reihe (Schritt A6): acht Plätze, die gewählte Klasse «über 25 kWp» markiert ihre drei Rohklassen; leere Plätze
    // ohne Balken, nichts heißt «alle».
    expect(groesse.querySelectorAll('.col')).toHaveLength(8)
    const markiert = groesse.querySelectorAll('[data-markiert="ja"]')
    expect(Array.from(markiert).map((x) => x.getAttribute('title')?.split(':')[0])).toEqual(
      ['über 25 bis 30', 'über 30 bis 40', 'über 40'])
    expect(groesse.querySelectorAll('.col.luecke')).toHaveLength(6)
    const verteilung = flaeche('Verteilung des Jahresertrags')
    expect(verteilung.querySelectorAll('.col')).toHaveLength(10)
    expect(verteilung.querySelectorAll('.col.luecke')).toHaveLength(10)
    expect(Array.from(document.querySelectorAll('.col')).map((x) => x.getAttribute('title'))).not.toContainEqual(expect.stringMatching(/^alle/))
    expect(text()).not.toContain('zusammengelegt')
    // Zeilen-Liste ohne Anlage: keine Zeile.
    expect(flaeche('Jahresertrag nach Jahr der Inbetriebnahme').querySelectorAll('.hrow:not(.hhead)')).toHaveLength(0)
    expect(text()).toContain('Die Säulen zeigen alle Größen; die gewählte Größe ist hervorgehoben.')
    expect(within(flaeche('Jahresertrag nach Ausrichtung')).queryAllByText('Süd')).toHaveLength(0)
    // Felder ohne Wert im Raster, Kacheln ohne Wert: «keine Anlage».
    expect(text()).toContain('keine Anlage')
    expect(text()).not.toMatch(/weniger als \d/)
    expect(flaeche('Ertrag gegen langjähriges Soll').querySelectorAll('.hc.leer').length).toBeGreaterThan(20)
    expect(text()).toContain('Photovoltaik · Saarland')
    // Die Listen der Antwort: nur Klassen mit Anlage in der Region, dazu die gewählte.
    const groessen = Array.from(screen.getByRole('combobox', { name: 'Größe' }).querySelectorAll('option')).map((o) => o.textContent)
    expect(groessen).toEqual(['Alle Größen', 'bis 7 kWp', 'über 7 bis 10 kWp', 'über 25 kWp'])
  })
})

describe('Seite «Balkonkraftwerk»', () => {
  it('Vorgabe: jede Fläche, Durchschnitt der Erzeugung je Gerät, kein höchster Monatswert', async () => {
    oeffnen('/balkonkraftwerk', () => bkwVorgabe)
    expect(await screen.findByText('Anlagen mit Balkonkraftwerk')).toBeInTheDocument()
    expect(titelDerFlaechen()).toEqual([
      'Erzeugung je Monat', 'Verbreitung nach Region', 'Ertrag je kWp: Balkon gegen Dach', 'Allein oder zusätzlich', 'Nach Größe',
    ])
    expect(text()).toContain('25 von 100 Anlagen')
    expect(text()).toContain('Erzeugt im März 2030')
    expect(text()).toContain('Durchschnitt 41,1 · 15 Anlagen')   // Erzeugung je Gerät
    expect(text()).toContain('enthält der gemeldete Ertrag dessen Erzeugung')
    expect(text()).not.toMatch(/Höchst|Was davon im Haus|Rechnet es sich/i)
    // Erzeugung je Monat: drei Säulen 2030
    expect(flaeche('Erzeugung je Monat').querySelectorAll('.col')).toHaveLength(3)
    // Verbreitung (Teil 1 von A4): Zeilen ohne Wert fehlen, der Satz nennt die Zahl der Antwort (`regionen_ohne_wert`).
    const verbreitung = flaeche('Verbreitung nach Region')
    expect(within(verbreitung).queryByText('keine Anlage')).toBeNull()
    expect(verbreitung.querySelectorAll('.hrow:not(.hhead)')).toHaveLength(7)   // sieben Regionen mit Wert, kein «übrige»; MV und XX ohne Wert fehlen
    expect(verbreitung.textContent).not.toContain('übrige')
    expect(verbreitung.textContent?.replace(/[\u00a0\u202f]/g, ' ')).toContain('Eine Region hat kein Balkonkraftwerk und steht hier ohne Wert.')
    // Nach Größe (Teil 1 von A4): der Wert ist selbst eine Anlagenzahl — eine Zahlenspalte, keine Spalte «Anl.».
    const groesse = flaeche('Nach Größe')
    expect(groesse.querySelector('.hrows.eine-zahl')).not.toBeNull()
    expect(groesse.querySelectorAll('.hrow .n')).toHaveLength(0)
    expect(within(groesse).queryByText('Anl.')).toBeNull()
    expect(verbreitung.querySelectorAll('.hrow .n').length).toBeGreaterThan(0)   // Gegenprobe: Anteil mit Spalte «Anl.»
    // Filterzeile: Zeitraum und Klasse der Modulleistung, keine Region und keine Größe
    expect(screen.getByRole('combobox', { name: 'Modulleistung' })).toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Region' })).toBeNull()
    expect(abrufe).toEqual(['/api/dz/balkonkraftwerk'])
  })

  it('Klasse über «12 Monate»: nur `z` und `b` gehen in den Abruf, markierte Klasse, Zeitraum-Satz', async () => {
    oeffnen('/balkonkraftwerk?z=12m&b=bis-800&r=NW&g=7-10', () => bkwKlasse)
    expect(await screen.findByText('Anlagen mit Balkonkraftwerk')).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/balkonkraftwerk?z=12m&b=bis-800'])
    expect(text()).toContain('12 Monate: März 2029 bis Februar 2030. Der März 2030 ist noch vorläufig und zählt hier noch nicht.')
    const zeile = flaeche('Nach Größe').querySelector('.hrow.hervor .nm')
    expect(zeile?.textContent).toBe('bis 800 Wp')
    expect(text()).toContain('Balkonkraftwerk · Module bis 800 Wp')
  })

  it('Werte ohne Anlage: Lücken in den Säulen mit «keine Anlage»', async () => {
    oeffnen('/balkonkraftwerk?b=ueber-2000', () => bkwVerborgen)
    expect(await screen.findByText('Anlagen mit Balkonkraftwerk')).toBeInTheDocument()
    const saeulen = flaeche('Erzeugung je Monat')
    expect(saeulen.querySelectorAll('.col.luecke')).toHaveLength(2)
    expect(within(saeulen).getByText('Säulen ohne Balken: keine Anlage.')).toBeInTheDocument()
    expect(document.querySelector('.segbar')).toBeNull()   // «nur Balkonkraftwerk» verborgen: kein Teilbalken
  })
})

describe('Navigation', () => {
  it('neun Einträge: Lage · Photovoltaik · Balkonkraftwerk · Prognose & Wetter · Speicher · Wärmepumpe · E-Mobilität · Anlage wie meine · Daten & Methode; ein Wechsel behält die Adresse, jede Seite sendet ihre Filter', async () => {
    oeffnen('/?z=12m&r=NW', (url) => (url.includes('photovoltaik') ? pvRegion : url.includes('balkon') ? bkwKlasse
      : url.includes('speicher') ? spKlasse : url.includes('wetter') ? wetterVorgabe : lageVorgabe))
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Themen' })
    expect(within(nav).getAllByRole('link').map((l) => l.textContent)).toEqual(
      ['Lage', 'Photovoltaik', 'Balkonkraftwerk', 'Prognose & Wetter', 'Speicher', 'Wärmepumpe', 'E-Mobilität', 'Anlage wie meine',
        'Daten & Methode'])
    await act(async () => fireEvent.click(within(nav).getByRole('link', { name: 'Photovoltaik' })))
    expect(await screen.findByText('Jahresertrag, Median')).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Photovoltaik' })).toHaveClass('on')
    await act(async () => fireEvent.click(within(nav).getByRole('link', { name: 'Balkonkraftwerk' })))
    expect(await screen.findByText('Anlagen mit Balkonkraftwerk')).toBeInTheDocument()
    await act(async () => fireEvent.click(within(nav).getByRole('link', { name: 'Prognose & Wetter' })))
    expect(await screen.findByRole('heading', { name: 'Prognose und Wetter im Rückblick' })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Prognose & Wetter' })).toHaveClass('on')
    await act(async () => fireEvent.click(within(nav).getByRole('link', { name: 'Speicher' })))
    expect(await screen.findByText('Anlagen mit Speicher')).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Speicher' })).toHaveClass('on')
    expect(abrufe).toEqual(['/api/dz/lage?z=12m&r=NW', '/api/dz/photovoltaik?z=12m&r=NW', '/api/dz/balkonkraftwerk?z=12m',
      '/api/dz/wetter?z=12m&r=NW', '/api/dz/speicher?z=12m'])
  })
})
