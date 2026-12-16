// Seiten «Speicher», «Wärmepumpe», «E-Mobilität» und die drei Kurzkarten auf «Lage» (Schritt A4) an gestellten Antworten
// (frontend/src/dz/beispiele/gestellt-*.json: erfundene Zahlen einer Testwelt, Stand 2030 — keine Antwort des Bestands,
// Bau-Konzept §2 Regel 18). Dass die gestellten Dateien die Form der echten Antwort haben, prüft der Server
// (backend/tests/test_dz_lage.py::test_gestellte_beispiele_haben_die_form_der_antwort).
import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ROUTER_ZUKUNFT, Rahmen } from '../App'
import emVerborgen from '../beispiele/gestellt-emobilitaet-verborgen.json'
import emVorgabe from '../beispiele/gestellt-emobilitaet-vorgabe.json'
import emZwoelf from '../beispiele/gestellt-emobilitaet-zwoelf.json'
import lageGesamt from '../beispiele/gestellt-lage-gesamt.json'
import lageRegion from '../beispiele/gestellt-lage-region.json'
import lageVorgabe from '../beispiele/gestellt-lage-vorgabe.json'
import spKlasse from '../beispiele/gestellt-speicher-klasse.json'
import spVerborgen from '../beispiele/gestellt-speicher-verborgen.json'
import spVorgabe from '../beispiele/gestellt-speicher-vorgabe.json'
import wpBauart from '../beispiele/gestellt-waermepumpe-bauart.json'
import wpGesamt from '../beispiele/gestellt-waermepumpe-gesamt.json'
import wpVorgabe from '../beispiele/gestellt-waermepumpe-vorgabe.json'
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

/** Seitentext mit gewöhnlichen Leerzeichen (vor Einheiten und in Tausendern stehen geschützte). */
const text = () => (document.body.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')
const flaeche = (titel: string) => screen.getByRole('heading', { name: titel }).closest('section') as HTMLElement
const titelDerFlaechen = () => Array.from(document.querySelectorAll('h2.pt')).map((h) => h.textContent)
const VERBOTEN = /Größter|größte|Höchst|höchst|kleinste|niedrigst|Wärme je kWh Strom|Entladen zu geladen/

describe('Seite «Speicher»', () => {
  it('Vorgabe: jede Fläche, Durchschnitt unter dem Median, kein größter Speicher, nur `z` und `k`', async () => {
    oeffnen('/speicher?r=NW&g=7-10', () => spVorgabe)
    expect(await screen.findByText('Anlagen mit Speicher')).toBeInTheDocument()
    expect(titelDerFlaechen()).toEqual([
      'Wirkungsgrad und Zyklen nach Größe', 'Kapazität', 'Autarkie im Jahresgang nach Speichergröße',
      'Wirkungsgrad im November 2030', 'Wirkungsgrad je Monat', 'Vollzyklen je Monat',
    ])
    expect(text()).toContain('14 von 14 Anlagen')
    expect(text()).toContain('Durchschnitt 0,81 · 14 Anlagen')        // Kachel Speicher je kWp
    expect(text()).toContain('Vollzyklen, Durchschnitt')               // kleine Zeile unter dem Median
    expect(text()).toContain('9,7–9,7kWh')                           // mittlere Hälfte aus q1 und q3 der Antwort
    expect(text()).not.toMatch(VERBOTEN)
    expect(screen.getByRole('combobox', { name: 'Kapazität' })).toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Region' })).toBeNull()
    expect(flaeche('Autarkie im Jahresgang nach Speichergröße').textContent).toContain('über 0 bis 0,7 kWh je kWp')
    // Feste Reihe der Kapazität (Schritt A6): sechs Plätze, zwei leer; die Tabelle nur mit Klassen mit Anlage.
    expect(flaeche('Kapazität').querySelectorAll('.col')).toHaveLength(6)
    expect(flaeche('Kapazität').querySelectorAll('.col.luecke')).toHaveLength(2)
    expect(Array.from(flaeche('Wirkungsgrad und Zyklen nach Größe').querySelectorAll('tbody tr td:first-child'))
      .map((x) => x.textContent)).toEqual(['bis 5 kWh', 'über 5 bis 8 kWh', 'über 8 bis 10 kWh', 'über 10 bis 15 kWh'])
    expect(text()).not.toContain('zusammengelegt')
    expect(abrufe).toEqual(['/api/dz/speicher'])
  })

  it('Klasse über «12 Monate»: markierte Klasse in Tabelle und Säulen, Vollzyklen je Monat, Netzladung', async () => {
    oeffnen('/speicher?z=12m&k=alle&w=luft_wasser', () => spKlasse)
    expect(await screen.findByText('Anlagen mit Speicher')).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/speicher?z=12m&k=alle'])
    // Die Klasse «alle» der Filterzeile deckt jede Rohklasse: alle Zeilen und alle Säulen markiert.
    expect(flaeche('Wirkungsgrad und Zyklen nach Größe').querySelectorAll('tr.hervor')).toHaveLength(4)
    expect(document.querySelectorAll('[data-markiert="ja"]')).toHaveLength(6)
    // Regel 20: jede Anlage mit ihren Monaten — der Hinweis «mit jedem Monat» entfällt, Mengen heißen «… je Monat».
    expect(text()).not.toContain('mit jedem Monat')
    expect(text()).toContain('Vollzyklen je Monat, Median8,7 · 14 Anlagen')
    expect(flaeche('Wirkungsgrad und Zyklen nach Größe').querySelector('thead')?.textContent).toContain('Vollzyklen je Monat')
    // Regel 22: «Anlagen mit Netzladung» und der Median des Anteils an der Ladung mit der Unterzeile, kein Durchschnitt.
    const netz = Array.from(document.querySelectorAll('.k')).find((k) => k.querySelector('.kl')?.textContent === 'Anteil der Netzladung an der Ladung')
    expect((netz?.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')).toBe(
      'Anteil der Netzladung an der Ladung11,8% Medianin Monaten mit Netzladung · 5 Anlagenmittlere Hälfte 7,9 % bis 18,2 %')
    expect(text()).toContain('Anlagen mit Netzladung35,7%5 von 14 Anlagen')
    expect(text()).toContain('Speicher · Kapazität alle')
  })

  it('Werte ohne Anlage: «keine Anlage» (Mindestgruppe eins aus dem Kopf) statt einer Zahl', async () => {
    oeffnen('/speicher?z=2029-10', () => spVerborgen)
    expect(await screen.findByText('Anlagen mit Speicher')).toBeInTheDocument()
    expect(within(flaeche('Wirkungsgrad im Oktober 2029')).getAllByText(wenigerAls(spVerborgen.kopf.mindestgruppe)).length).toBeGreaterThan(0)
    expect(text()).not.toMatch(/weniger als \d/)
  })
})

describe('Seite «Wärmepumpe»', () => {
  it('Vorgabe: jede Fläche, Bauarten aus der Antwort, passiv gekühlt genannt, keine «Wärme je kWh Strom»', async () => {
    oeffnen('/waermepumpe', () => wpVorgabe)
    expect(await screen.findByText('Anlagen mit Wärmepumpe')).toBeInTheDocument()
    expect(titelDerFlaechen()).toEqual([
      'Arbeitszahl nach Bauart', 'Arbeitszahl nach Region', 'Je Anlage im November 2030', 'Arbeitszahl im Jahresgang',
      'Strom je Monat',
    ])
    expect(text()).toContain('Passiv gekühlte Anlagen tragen keine Arbeitszahl')
    expect(text()).toContain('Durchschnitt 3,31 · 5 Anlagen')        // Kachel Arbeitszahl
    expect(text()).toContain('Arbeitszahl, Durchschnitt')
    expect(text()).not.toMatch(VERBOTEN)
    const bauart = flaeche('Arbeitszahl nach Bauart')
    // Nur Bauarten mit Anlagenzahl (der Server lässt die übrigen weg); die Seite filtert nicht.
    expect(Array.from(bauart.querySelectorAll('tbody tr td:first-child')).map((t) => t.textContent)).toEqual(['Luft-Wasser', 'Sole-Wasser'])
    const wahl = screen.getByRole('combobox', { name: 'Bauart' })
    expect(Array.from(wahl.querySelectorAll('option')).map((o) => o.textContent)).toEqual(['Alle Bauarten', 'Luft-Wasser', 'Sole-Wasser'])
    expect(abrufe).toEqual(['/api/dz/waermepumpe'])
  })

  it('Bauart über «12 Monate»: markierte Bauart, nur `z` und `w` im Abruf', async () => {
    oeffnen('/waermepumpe?z=12m&w=luft_wasser&k=alle', () => wpBauart)
    expect(await screen.findByText('Anlagen mit Wärmepumpe')).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/waermepumpe?z=12m&w=luft_wasser'])
    expect(flaeche('Arbeitszahl nach Bauart').querySelector('tr.hervor td')?.textContent).toBe('Luft-Wasser')
    expect(text()).toContain('Wärmepumpe · Luft-Wasser')
    expect(text()).not.toContain('mit jedem Monat')
    expect(text()).toContain('Strom je Anlage je Monat in 12 Monaten')
    expect(text()).toContain('Wärme je Monat, Median')
  })

  it('«Gesamt»: Werte je Anlage (Regel 20), ohne Vorjahr; Summen bleiben', async () => {
    oeffnen('/waermepumpe?z=gesamt', () => wpGesamt)
    expect(await screen.findByText('Anlagen mit Wärmepumpe')).toBeInTheDocument()
    expect(text()).not.toContain('keinen Wert je Anlage')
    expect(screen.queryAllByRole('button', { name: /etwa «12 Monate»/ })).toHaveLength(0)
    expect(text()).toContain('Arbeitszahl über die ganze Zeit, Median')
    expect(text()).toContain('Strom je Anlage je Monat über die ganze Zeit')
    // Das Vorjahr gibt es bei «Gesamt» nicht: die Kachel nennt den Grund statt «weniger als …».
    const vorjahr = Array.from(document.querySelectorAll('.k')).find((k) => k.querySelector('.kl')?.textContent === 'Arbeitszahl im Vorjahr')
    expect(vorjahr?.textContent).toContain('über die ganze Zeit gibt es kein Vorjahr')
    expect(text()).toContain('Wärme zusammen, gezeigte Monate')
    expect(abrufe).toEqual(['/api/dz/waermepumpe?z=gesamt'])
  })
})

describe('Seite «E-Mobilität»', () => {
  it('Vorgabe: jede Fläche, nur privat genutzte Fahrzeuge, nur der Zeitraum als Filter', async () => {
    oeffnen('/e-mobilitaet?r=NW&k=alle', () => emVorgabe)
    expect(await screen.findByText('Anlagen mit E-Auto')).toBeInTheDocument()
    expect(titelDerFlaechen()).toEqual([
      'Nach Fahrleistung', 'Ladung im November 2030', 'Ladevorgänge im November 2030',
      'Anteil Sonne an der Wallbox im Jahresgang', 'Verbrauch je 100 km', 'Ladevorgänge je Monat', 'Energie je Ladevorgang',
    ])
    expect(text()).toContain('nur privat genutzte Fahrzeuge')
    expect(text()).toContain('durchgehend 0 %')
    expect(text()).toContain('mit Ladeverlusten')
    // Jede Summe trägt ihre eigene Anlagenzahl: Wallbox und E-Autos je mit ihrer Zahl.
    const wb = Array.from(document.querySelectorAll('.k')).find((k) => k.querySelector('.kl')?.textContent?.startsWith('An der Wallbox geladen'))
    expect((wb?.querySelector('.kn')?.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')).toBe('5 AnlagenLadung der E-Autos 120 kWh · 5 Anlagen')
    expect(text()).toContain('Davon aus PV, Durchschnitt')
    expect(text()).not.toMatch(VERBOTEN)
    expect(text()).not.toMatch(/unterwegs geladen|Rückspeis/i)
    expect(screen.queryAllByRole('combobox')).toHaveLength(0)
    expect(abrufe).toEqual(['/api/dz/emobilitaet'])
  })

  it('«12 Monate» und verborgene Vorjahreswerte', async () => {
    oeffnen('/e-mobilitaet?z=12m', () => emZwoelf)
    expect(await screen.findByText('Anlagen mit E-Auto')).toBeInTheDocument()
    expect(text()).not.toContain('mit jedem Monat')
    expect(text()).toContain('Fahrleistung je Anlage je Monat in 12 Monaten')
    expect(text()).toContain('Ladung des E-Autos je Monat, Median')
    expect(text()).toContain('Ladevorgänge je Monat, Median')
    expect(text()).toContain('Elektrisch gefahren, gezeigte Monate')
    expect(abrufe).toEqual(['/api/dz/emobilitaet?z=12m'])
  })

  it('Verborgen: das Vorjahr ohne Anlage', async () => {
    oeffnen('/e-mobilitaet?z=2029-10', () => emVerborgen)
    expect(await screen.findByText('Anlagen mit E-Auto')).toBeInTheDocument()
    expect(text()).toContain('Ein Monat ohne Anlage bleibt eine Lücke.')
    expect(text()).not.toMatch(/weniger als \d/)
  })
})

describe('Kurzkarten auf «Lage»', () => {
  it('drei Karten mit Werten aus der Antwort, Verweis mit der Adresse', async () => {
    oeffnen('/?z=12m&r=NW', () => lageRegion)
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    const karten = document.querySelector('.kurzkarten') as HTMLElement
    expect(Array.from(karten.querySelectorAll('h2.pt')).map((h) => h.textContent)).toEqual(['Speicher', 'Wärmepumpe', 'E-Mobilität'])
    const t = (karten.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')
    expect(t).toContain('Anlagen mit Speicher: 6 von 20 Anlagen')
    expect(t).toContain('Anlagen mit Wärmepumpe: keine Anlage')
    expect(t).toContain('Durchschnitt 10,5 kWh')
    expect(t).toContain('Arbeitszahl, Mediankeine Anlage')
    const links = within(karten).getAllByRole('link')
    expect(links.map((l) => l.getAttribute('href'))).toEqual(['/speicher?z=12m&r=NW', '/waermepumpe?z=12m&r=NW', '/e-mobilitaet?z=12m&r=NW'])
  })

  it('Vorgabe mit Werten; «Gesamt» ohne Wert je Anlage', async () => {
    oeffnen('/', () => lageVorgabe)
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    const t = ((document.querySelector('.kurzkarten') as HTMLElement).textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')
    expect(t).toContain('Werte je Anlage im März 2030')
    expect(t).toContain('Arbeitszahl, Median3,46 · 12 Anlagen')
    expect(t).toContain('Verbrauch je 100 km, Median19,8 kWh · 6 Anlagen')
  })

  it('«Gesamt»: die Lagen im Zeitraum tragen Werte je Anlage (Regel 20), Mengen je Monat', async () => {
    oeffnen('/?z=gesamt', () => lageGesamt)
    expect(await screen.findByText('Installierte Leistung')).toBeInTheDocument()
    const t = ((document.querySelector('.kurzkarten') as HTMLElement).textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')
    expect(t).toContain('Kapazität, Median9,5 kWh')
    expect(t).not.toContain('kein Wert je Anlage')
    expect(t).toContain('Wirkungsgrad, Median88,6 %')
    expect(t).toContain('Strom je Monat, Median310 kWh')
    expect(t).toContain('Ladung an der Wallbox je Monat, Median160 kWh')
  })
})
