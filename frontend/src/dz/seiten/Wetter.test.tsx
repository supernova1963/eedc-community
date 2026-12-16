// Seite «Prognose und Wetter im Rückblick» und der Sonnenschein auf «Lage» und «Photovoltaik» (Schritt A6) an gestellten
// Antworten (frontend/src/dz/beispiele/gestellt-*.json: erfundene Zahlen, erfundener Stand 2030, kein Wert des Deutschen
// Wetterdienstes). Dass die gestellten Dateien die Form der echten Antwort haben, prüft der Server
// (backend/tests/test_dz_lage.py).
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ROUTER_ZUKUNFT, Rahmen } from '../App'
import lageRegion from '../beispiele/gestellt-lage-region.json'
import lageVorgabe from '../beispiele/gestellt-lage-vorgabe.json'
import pvRegion from '../beispiele/gestellt-photovoltaik-region.json'
import pvVorgabe from '../beispiele/gestellt-photovoltaik-vorgabe.json'
import wetterFehlt from '../beispiele/gestellt-wetter-fehlt.json'
import wetterGemeinsam from '../beispiele/gestellt-wetter-gemeinsam.json'
import wetterJahr from '../beispiele/gestellt-wetter-jahr.json'
import wetterOhne from '../beispiele/gestellt-wetter-ohne-reihe.json'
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
const text = (el: Element = document.body) => (el.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ')
const flaeche = (titel: string) => screen.getByRole('heading', { name: titel }).closest('section') as HTMLElement
const titelDerFlaechen = () => Array.from(document.querySelectorAll('h2.pt')).map((h) => h.textContent)
const kachelTitel = () => Array.from(document.querySelectorAll('.wetter-kacheln .kl')).map((k) => k.textContent)
// Quellenzeile in drei Fassungen (teile/Reihe.tsx, Schritt A7): Prozent abgeleitet · Prozent und Abweichung · nichts abgeleitet.
const QUELLE = 'Datenbasis: Deutscher Wetterdienst, Gebietsmittel; Prozent des Mittels daraus berechnet · CC BY 4.0 · Stand 02.04.2030'
const QUELLE_ABWEICHUNG = 'Datenbasis: Deutscher Wetterdienst, Gebietsmittel; Prozent des Mittels und Abweichung daraus berechnet · CC BY 4.0 · Stand 02.04.2030'
const quellenzeilen = (el: Element = document.body) => Array.from(el.querySelectorAll('p.quelle')).map((q) => text(q).trim())
const FEHLT = 'Die Reihe des Deutschen Wetterdienstes liegt noch nicht vor.'

describe('Seite «Prognose und Wetter»', () => {
  it('mit Reihe: Kacheln mit Hochrechnung, Flächen, Quellenzeile, Stand in der Statusleiste, Länder mit Spalte «Ertrag/Soll», vorläufiger Monat', async () => {
    oeffnen('/prognose-und-wetter', () => wetterVorgabe)
    expect(await screen.findByRole('heading', { name: 'Prognose und Wetter im Rückblick' })).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/wetter'])
    expect(kachelTitel()).toEqual(['Ertrag 2030 bis Februar', 'Ertrag gegen Soll 2030', 'Sonnenschein 2030', 'Hochrechnung 2030',
      'Soll 2030, ganzes Jahr'])
    expect(text()).toContain('964kWh/kWp')                            // Hochrechnung (Zahl und Einheit in der Kachel)
    expect(text()).toContain('abgeleitet: Ertrag bis Februar plus Soll der fehlenden Monate · 98 Anlagen')
    expect(text()).toContain('113%')                                  // Sonnenschein des Jahres in Prozent des Mittels
    expect(text()).toContain('des Mittels 1991–2020, Deutschland, Januar bis Februar')
    expect(titelDerFlaechen()).toEqual(['Sonne und Ertrag 2030', 'Sonnenschein im März 2030', 'Jahr 2030: Ertrag und Soll',
      'Jahr 2030 in Zahlen', 'Monate 2030 neben dem Wetterdienst', 'Die Quellen daneben'])
    expect(text(document.querySelector('.strip')!)).toContain('Wetterdienst Stand 02.04.2030')
    // Quellenzeile an jeder Fläche mit Werten der Reihe, an einer Stelle gebildet
    // — die Fassung folgt dem, was die Fläche aus der Reihe berechnet: Prozent, oder Prozent und Abweichung.
    for (const t of ['Sonne und Ertrag 2030', 'Sonnenschein im März 2030', 'Jahr 2030 in Zahlen']) {
      expect(quellenzeilen(flaeche(t))).toEqual([QUELLE])
    }
    expect(quellenzeilen(flaeche('Monate 2030 neben dem Wetterdienst'))).toEqual([QUELLE_ABWEICHUNG])
    expect(quellenzeilen()).toEqual([QUELLE, QUELLE, QUELLE, QUELLE, QUELLE_ABWEICHUNG])   // dazu die Kacheln (Prozent)
    expect(text()).not.toMatch(/aus der Reihe gebildet|Quelle: Deutscher/)
    expect(flaeche('Sonne und Ertrag 2030').querySelector('p.quelle a')?.textContent).toBe('Deutscher Wetterdienst, Gebietsmittel')
    expect(text(flaeche('Jahr 2030: Ertrag und Soll'))).not.toContain('Quelle:')   // nur Werte aus Anlagen
    // zwei Linien, beide in Prozent ihres langjährigen Werts; Fußnote zum Zeitraum des Solls
    const sonne = flaeche('Sonne und Ertrag 2030')
    expect(text(sonne)).toContain('Sonnenscheindauer gegen Mittel 1991–2020, Deutschland')
    expect(text(sonne)).toContain('die Linien zeigen dieselbe Richtung, nicht dieselbe Größe')
    // Länder: nach Prozent geordnet, Deutschland zuletzt und gewählt; Spalte «Ertrag/Soll» mit Wert und Anlagenzahl,
    // ohne Anlage «keine Anlage»
    const laender = flaeche('Sonnenschein im März 2030')
    const zeilen = Array.from(laender.querySelectorAll('.hrow.land:not(.hhead)'))
    expect(zeilen.map((z) => z.getAttribute('data-region'))[0]).toBe('RP')        // 115 %
    expect(zeilen[zeilen.length - 1].getAttribute('data-region')).toBe('DE')
    expect(zeilen[zeilen.length - 1]).toHaveClass('hervor')
    const bw = laender.querySelector('[data-region="BW"]')!
    expect(text(bw.querySelector('.egs')!)).toBe('101 % 14')
    expect(text(bw.querySelector('.v')!)).toBe('100')
    expect(text(bw.querySelector('.n')!)).toBe('117,8')
    expect(text(laender.querySelector('[data-region="BB"] .egs')!)).toBe('keine Anlage')
    expect(text(laender)).toContain('Berlin führt der Wetterdienst mit Brandenburg, Hamburg und Bremen mit Niedersachsen')
    expect(text(laender)).toContain('Die Zeile «Deutschland» zählt bei «Ertrag gegen Soll» die Anlagen der deutschen Regionen; die Monatstabelle zählt alle Anlagen der Auswahl.')
    // Jahr: gestrichelt zur Hochrechnung und zum Soll des ganzen Jahres
    const jahr = flaeche('Jahr 2030: Ertrag und Soll')
    expect(text(jahr)).toContain('Hochrechnung bis Dezember, abgeleitet')
    expect(text(jahr)).toContain('Soll des ganzen Jahres')
    expect(text(flaeche('Jahr 2030 in Zahlen'))).toContain('Hochrechnung für das ganze Jahr')
    // Jahr (Gernot 16.12.2026): jede Anlage zählt in ihren Monaten, die Linien sind die laufende Summe der Monatswerte.
    expect(text()).toContain('Summe der Monatswerte seit Januar · Februar: 100 Anlagen')
    expect(text(jahr)).toContain('Aufgelaufene kWh je kWp seit Januar, laufende Summe der Monatswerte')
    expect(text(jahr)).toContain('Gestrichelt: vom Stand Ende Februar zur Hochrechnung — der Ertrag bis Februar plus das Soll der fehlenden Monate, abgeleitet, keine Vorhersage — und zum Soll des ganzen Jahres. Dazwischen liegen keine Werte.')
    expect(text(jahr)).toContain('Der Monatswert ist der Median der Anlagen, die den Monat gesendet haben; die Linien sind die laufende Summe dieser Monatswerte.')
    const inZahlen = flaeche('Jahr 2030 in Zahlen')
    expect(text(inZahlen)).toContain('kWh je kWp; Ertrag und Soll als laufende Summe der Monatswerte')
    expect(text(inZahlen)).toContain('Anlagen mit mindestens einem Monat100')
    expect(text()).not.toMatch(/mit jedem Monat|je Anlage der Ertrag|Median je Anlage, aufgelaufen|keine Summe von Medianen/)
    // Tabelle: der vorläufige Monat gekennzeichnet, Abweichung mit Vorzeichen
    const maerz = document.querySelector('tr[data-monat="2030-03"]')!
    expect(text(maerz)).toContain('Märzvorläufig')
    expect(text(maerz)).toContain('−1,2')
    expect(text(document.querySelector('tr[data-monat="2030-02"]')!)).toContain('+0,6')
    // nicht auf der Seite
    expect(text()).not.toMatch(/Vorhersagen im Rückblick|Güte nach Quelle|Wetteraussicht|Deutschland gesamt|Feldstudie|Kraftfahrt/)
    expect(text()).not.toContain(FEHLT)
  })

  it('früheres Jahr: keine Hochrechnung, keine gestrichelte Linie', async () => {
    oeffnen('/prognose-und-wetter?z=2029', () => wetterJahr)
    expect(await screen.findByRole('heading', { name: 'Jahr 2029: Ertrag und Soll' })).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/wetter?z=2029'])
    expect(kachelTitel()).toEqual(['Ertrag 2029 bis Dezember', 'Ertrag gegen Soll 2029', 'Sonnenschein 2029', 'Soll 2029, ganzes Jahr'])
    expect(text()).not.toMatch(/Hochrechnung 2029|Hochrechnung für das ganze Jahr|Hochrechnung bis Dezember/)
    expect(text(flaeche('Jahr 2029: Ertrag und Soll'))).toContain('Das Jahr ist abgeschlossen; eine Hochrechnung gibt es nur im laufenden Jahr.')
    expect(document.querySelector('.ln-strich')).toBeNull()
  })

  it('Quelle fehlt: der Satz an jeder Fläche der Reihe, alles aus Anlagen bleibt', async () => {
    oeffnen('/prognose-und-wetter', () => wetterFehlt)
    expect(await screen.findByRole('heading', { name: 'Sonne und Ertrag 2030' })).toBeInTheDocument()
    expect(text()).not.toContain('Quelle:')
    expect(text(document.querySelector('.strip')!)).toContain('Wetterdienst noch keine Reihe')
    for (const t of ['Sonne und Ertrag 2030', 'Sonnenschein im März 2030', 'Jahr 2030 in Zahlen', 'Monate 2030 neben dem Wetterdienst']) {
      expect(text(flaeche(t))).toContain(FEHLT)
    }
    expect(text(flaeche('Sonne und Ertrag 2030'))).not.toContain('Sonnenscheindauer gegen Mittel')
    // aus Anlagen: Kacheln, Spalte «Ertrag/Soll», Ertrag in der Tabelle
    expect(text()).toContain('Hochrechnung 2030')
    expect(text(document.querySelector('[data-region="BW"] .egs')!)).toBe('101 % 14')
    expect(text(document.querySelector('[data-region="BW"] .v')!)).toBe('–')
    expect(text(document.querySelector('tr[data-monat="2030-01"]')!)).toContain('101 %')
  })

  it('Region ohne Reihe (r=AT): der Satz statt der Reihe, Liste der Länder ohne Markierung, Anlagen bleiben', async () => {
    oeffnen('/prognose-und-wetter?r=AT', () => wetterOhne)
    expect(await screen.findByRole('heading', { name: 'Sonne und Ertrag 2030' })).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/wetter?r=AT'])
    const satz = 'Für Österreich führt der Deutsche Wetterdienst keine Reihe.'
    for (const t of ['Sonne und Ertrag 2030', 'Jahr 2030 in Zahlen', 'Monate 2030 neben dem Wetterdienst']) {
      expect(text(flaeche(t))).toContain(satz)
    }
    expect(document.querySelectorAll('.hrow.land.hervor')).toHaveLength(0)
    expect(text(flaeche('Sonnenschein im März 2030'))).toContain(QUELLE)   // die Länder hängen nicht an der Region
    expect(screen.getByRole('heading', { name: /Prognose und Wetter im Rückblick/ }).textContent).toContain('Österreich')
    // der gewählte Wert bleibt in seiner Liste: das Auswahlfeld zeigt Österreich
    const auswahl = screen.getByRole('combobox', { name: 'Region' }) as HTMLSelectElement
    expect(auswahl.value).toBe('AT')
    expect(auswahl.selectedOptions[0].textContent).toBe('Österreich')
  })

  it('Region mit gemeinsamer Reihe (r=HB): Name der Reihe, Zeile markiert', async () => {
    oeffnen('/prognose-und-wetter?r=HB', () => wetterGemeinsam)
    expect(await screen.findByRole('heading', { name: 'Sonne und Ertrag 2030' })).toBeInTheDocument()
    expect(text()).toContain('Sonnenscheindauer gegen Mittel 1991–2020, Niedersachsen mit Hamburg und Bremen')
    expect(document.querySelector('[data-region="HB"]')).toHaveClass('hervor')
    expect(document.querySelector('[data-region="HB"] .nm')?.getAttribute('title')).toBe('Bremen (Reihe Niedersachsen mit Hamburg und Bremen)')
  })

  it('Filter: Zeitraum und Region, die Region wechselt die Adresse; nur `z` und `r` im Abruf', async () => {
    oeffnen('/prognose-und-wetter?g=7-10&b=bis-600', () => wetterVorgabe)
    expect(await screen.findByRole('heading', { name: 'Sonne und Ertrag 2030' })).toBeInTheDocument()
    expect(abrufe).toEqual(['/api/dz/wetter'])
    expect(screen.queryByRole('combobox', { name: 'Größe' })).toBeNull()
    expect(Array.from((screen.getByRole('combobox', { name: 'Region' }) as HTMLSelectElement).options).map((o) => o.value))
      .not.toContain('AT')
    await act(async () => fireEvent.change(screen.getByRole('combobox', { name: 'Region' }), { target: { value: 'HE' } }))
    expect(abrufe).toEqual(['/api/dz/wetter', '/api/dz/wetter?r=HE'])
  })
})

describe('Sonnenschein auf «Lage» und «Photovoltaik»', () => {
  it('«Lage»: Kachelkarte mit markierter Region, «·» ohne Reihe, Deutschland darunter, Quellenzeile', async () => {
    oeffnen('/?z=12m&r=NW', () => lageRegion)
    const titel = 'Sonnenschein in 12 Monaten, März 2029 bis Februar 2030'
    expect(await screen.findByRole('heading', { name: titel })).toBeInTheDocument()
    const f = flaeche(titel)
    expect(f.querySelector('[data-region="NW"]')).toHaveClass('markiert')
    expect(f.querySelectorAll('.tc.markiert')).toHaveLength(1)
    const at = f.querySelector('[data-region="AT"]')!
    expect(at).toHaveClass('ohne')
    expect(text(at)).toBe('AT·')
    expect(at.getAttribute('title')).toBe('Österreich: keine Reihe des Wetterdienstes')
    // Schritt A7: die Zahl der Kachel ist das Prozent des Mittels (wie die Farbe), der Titel nennt Land, Stunden und Prozent.
    const hb = f.querySelector('[data-region="HB"]')!
    expect(hb.getAttribute('title')).toMatch(/^Bremen: [\d\u202f]+,\d Stunden, \d+ % des Mittels 1991–2020$/)
    const prozentImTitel = hb.getAttribute('title')!.match(/, (\d+) % des Mittels/)![1]
    expect(text(hb)).toBe(`HB${prozentImTitel}`)
    expect(text(f)).toContain('Prozent des Mittels 1991–2020 je Land, Deutscher Wetterdienst; im Titel jeder Kachel auch die Stunden')
    expect(f.querySelectorAll('.tc[data-region]')).toHaveLength(18)
    expect(text(f)).toContain('Deutschland')
    expect(text(f)).toContain('12 Monate mit Wert der Reihe')
    expect(text(f)).toContain(QUELLE)
    expect(text(f)).not.toContain('keine Reihe.')
  })

  it('«Lage» mit Region ohne Reihe: der Satz über der Karte, die Karte bleibt; ohne Quelle nur der Satz', async () => {
    const ohne = { ...lageVorgabe, filter: { ...lageVorgabe.filter, r: 'AT' } }
    oeffnen('/?r=AT', () => ohne)
    expect(await screen.findByRole('heading', { name: 'Sonnenschein im März 2030' })).toBeInTheDocument()
    const f = flaeche('Sonnenschein im März 2030')
    expect(text(f)).toContain('Für Österreich führt der Deutsche Wetterdienst keine Reihe.')
    expect(f.querySelector('.tm')).not.toBeNull()
    expect(f.querySelector('[data-region="AT"]')).toHaveClass('markiert')
  })

  it('«Lage», Quelle fehlt: der Satz statt der Karte', async () => {
    const fehlt = { ...lageVorgabe, quelle: wetterFehlt.quelle }
    oeffnen('/', () => fehlt)
    expect(await screen.findByRole('heading', { name: 'Sonnenschein im März 2030' })).toBeInTheDocument()
    const f = flaeche('Sonnenschein im März 2030')
    expect(text(f)).toContain(FEHLT)
    expect(f.querySelector('.tm')).toBeNull()
  })

  it('«Photovoltaik»: Zeile im «Sonnenjahr» mit Quelle; Region; Region ohne Reihe mit dem Satz', async () => {
    oeffnen('/photovoltaik', () => pvVorgabe)
    expect(await screen.findByRole('heading', { name: 'Sonnenjahr 2030' })).toBeInTheDocument()
    let f = flaeche('Sonnenjahr 2030')
    expect(text(f)).toContain('Sonnenschein 2030 gegen Mittel 1991–2020Deutschland, Januar bis Februar113 %')
    expect(quellenzeilen(f)).toEqual([QUELLE])
  })

  it('«Photovoltaik» mit Region und ohne Reihe', async () => {
    oeffnen('/photovoltaik?r=NW', () => pvRegion)
    expect(await screen.findByRole('heading', { name: 'Sonnenjahr 2030' })).toBeInTheDocument()
    expect(text(flaeche('Sonnenjahr 2030'))).toContain('Nordrhein-Westfalen, Januar bis Februar103 %')
  })

  it('«Photovoltaik» mit Region ohne Reihe: der Satz statt der Zahl, keine Quellenzeile', async () => {
    const ohne = {
      ...pvVorgabe, filter: { ...pvVorgabe.filter, r: 'AT' },
      sonnenschein: { reihe: null, gemeinsam: false, ohne_reihe: true, jahr: 2030, sonnenjahr: null },
    }
    oeffnen('/photovoltaik?r=AT', () => ohne)
    expect(await screen.findByRole('heading', { name: 'Sonnenjahr 2030' })).toBeInTheDocument()
    const f = flaeche('Sonnenjahr 2030')
    expect(text(f)).toContain('Für Österreich führt der Deutsche Wetterdienst keine Reihe.')
    expect(text(f)).not.toContain('Quelle:')
    expect(within(f).queryByText(/% des Mittels/)).toBeNull()
  })
})
