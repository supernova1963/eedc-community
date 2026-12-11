import { render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { describe, expect, it } from 'vitest'

import { Messbalken, Rangbalken, Spanne } from './diagramme/Balken'
import { Saeulen } from './diagramme/Saeulen'
import { Kennzeile, Zahlkachel } from './diagramme/Kachel'
import { mitEinheit, zahl } from './format'
import { Statusleiste } from './teile/Statusleiste'
import type { Kopf, Wert } from './typen'
import {
  BALKONKRAFTWERK, GruppennameKontext, MindestgruppeKontext, WertText, WertZahl, abAnlagen, auswahlOhneWert, fussSatz, grauSatz, nichtWaehlbarSatz, restfallZahl,
  meldeSatz, mindestensAnlagen, ohneAnlage, ohneDatenImZeitraum, wenigerAls,
} from './wert'
import beispiel from './beispiele/gestellt-lage-vorgabe.json'

const UNTER: Wert = { status: 'unter_mindestgruppe' }
const kurz = (x: number) => zahl(x, 1)
const lang = (x: number) => mitEinheit(x, 'kWh/kWp', 1)

function mit(m: number, inhalt: ReactNode, gruppe: string | null = null) {
  const r = render(
    <MindestgruppeKontext.Provider value={m}>
      <GruppennameKontext.Provider value={gruppe}><div data-testid="probe">{inhalt}</div></GruppennameKontext.Provider>
    </MindestgruppeKontext.Provider>,
  )
  return { probe: screen.getByTestId('probe'), unmount: r.unmount }
}

/** Alle Ziffernfolgen im gerenderten Text. */
const ziffern = (text: string | null) => text?.match(/\d+/g) ?? []

/** Eine Fläche aus allen Bausteinen, je mit einem Wert unter der Mindestgruppe. */
function Flaechen({ w }: { w: Wert }) {
  return (
    <div>
      <WertText w={w} format={kurz} />
      <Zahlkachel titel="Anlagen" fuss={<WertText w={w} format={kurz} />}><WertZahl w={w} format={kurz} /></Zahlkachel>
      <Kennzeile name="Vorjahr, Median" zusatz={<WertText w={w} format={kurz} />}><WertText w={w} format={kurz} /></Kennzeile>
      <Rangbalken zeilen={[{ schluessel: 'a', name: 'Bayern', w }, { schluessel: 'b', name: 'übrige', w, gedaempft: true }]}
        format={kurz} formatLang={lang} einheit="kWh/kWp" beschreibung="Jahresertrag" />
      <Messbalken titel="Meldestand" w={w} von={null} monat="Monat" />
      <Spanne w={w} format={lang} beschreibung="Ertrag" quartileAb={5} />
    </div>
  )
}

describe('wert.tsx — die vier Zustände der Antwortform', () => {
  it('ok: Zahl mit Anlagenzahl', () => {
    const { probe } = mit(3, <WertText w={{ status: 'ok', wert: 80.04, n: 60 }} format={kurz} />)
    expect(probe.textContent).toBe('80,0 · 60 Anlagen')
  })

  it('unter_mindestgruppe: «weniger als 3 Anlagen», außer der Mindestgruppe keine Ziffer', () => {
    const { probe } = mit(3, <Flaechen w={UNTER} />)
    expect(probe.textContent).toContain('weniger als 3 Anlagen')
    expect(ziffern(probe.textContent)).not.toHaveLength(0)
    expect(new Set(ziffern(probe.textContent))).toEqual(new Set(['3']))
    expect(probe.querySelector('[data-teil="median"]')).toBeNull()
  })

  it('Gegenprobe: die Zahl kommt aus dem Kopf der Antwort, ein gezeigter Wert trägt Ziffern', () => {
    const vier = mit(4, <Flaechen w={UNTER} />)
    expect(vier.probe.textContent).toContain('weniger als 4 Anlagen')
    expect(new Set(ziffern(vier.probe.textContent))).toEqual(new Set(['4']))
    vier.unmount()
    const ok = mit(3, <Flaechen w={{ status: 'ok', wert: 80.04, n: 60 }} />)
    expect(ok.probe.textContent).toContain('80,0')
    expect(ok.probe.textContent).toContain('60')
    expect(ok.probe.textContent).not.toContain('weniger als')
  })

  it('zusammengelegt: Name der Klasse mit der ganzen Spanne; uebrige: «übrige»', () => {
    const z = mit(3, <WertText w={{ status: 'zusammengelegt', wert: 4, n: 4 }} format={(x) => zahl(x)} />, 'über 30 kWp')
    expect(z.probe.textContent).toBe('4über 30 kWp · 4 Anlagen')
    z.unmount()
    const u = mit(3, <WertText w={{ status: 'uebrige', wert: 12000.4, n: 10 }} format={(x) => zahl(x)} />)
    expect(u.probe.textContent).toBe('12 000übrige · 10 Anlagen')
    // Gegenprobe: ok trägt keinen Zusatz
    u.unmount()
    const ok = mit(3, <WertText w={{ status: 'ok', wert: 4, n: 4 }} format={(x) => zahl(x)} />, 'über 30 kWp')
    expect(ok.probe.textContent).toBe('4 · 4 Anlagen')
  })

  it('Spanne: ohne Quartile in der Antwort nur die Marke, mit Quartilen das Band', () => {
    const ohne = mit(3, <Spanne w={{ status: 'ok', wert: 85.0, n: 3 }} format={lang} beschreibung="Ertrag" quartileAb={5} />)
    expect(ohne.probe.querySelector('[data-teil="median"]')).not.toBeNull()
    expect(ohne.probe.querySelector('[data-teil="band"]')).toBeNull()
    ohne.unmount()
    const mitQ = mit(3, <Spanne w={{ status: 'ok', wert: 80.0, n: 60, q1: 70.04, q3: 90.0 }} format={lang} beschreibung="Ertrag" quartileAb={5} />)
    expect(mitQ.probe.querySelector('[data-teil="band"]')).not.toBeNull()
    expect(mitQ.probe.textContent).toContain('70,0')
  })
})

describe('wert.tsx — die Sätze an einer Stelle (Schritt A5b): bei Mindestgruppe eins neu, bei drei wie bisher', () => {
  it('Mindestgruppe eins: «keine Anlage», «ohne Anlage», Fuß «manchmal ist es eine einzige», keine Ziffer', () => {
    expect(wenigerAls(1)).toBe('keine Anlage')
    expect(wenigerAls(1, BALKONKRAFTWERK)).toBe('kein Balkonkraftwerk')
    expect(`Ein Monat ${ohneAnlage(1)} bleibt eine Lücke in der Linie.`).toBe('Ein Monat ohne Anlage bleibt eine Lücke in der Linie.')
    expect(`Eine Klasse ${ohneAnlage(1)} ist mit ihrem Nachbarn zusammengelegt.`).toBe('Eine Klasse ohne Anlage ist mit ihrem Nachbarn zusammengelegt.')
    expect(`Ausrichtungen ${ohneAnlage(1)} fehlen.`).toBe('Ausrichtungen ohne Anlage fehlen.')
    expect(fussSatz(1)).toBe('Jede Zahl nennt, auf wie vielen Anlagen sie beruht — manchmal ist es eine einzige. ')
    expect(auswahlOhneWert(1)).toBe('Keine Anlage mit dieser Auswahl')
    expect(mindestensAnlagen(1)).toBe('mindestens einer Anlage')
    expect(abAnlagen(1)).toBe('ab einer Anlage')
    expect(meldeSatz(null, 1, 'November 2030')).toBe('Keine Anlage hat den November 2030 gemeldet')
    // Rechner, Schritt A6: die Null im Restfall und die Sätze an grauen Knöpfen — bei eins «0», bei drei «weniger als 3».
    expect(restfallZahl(1)).toBe('0')
    expect(restfallZahl(3)).toBe('weniger als 3')
    expect(nichtWaehlbarSatz(1, false)).toBe('Keine Anlage mit dieser Auswahl und Daten im Zeitraum')
    expect(nichtWaehlbarSatz(1, true)).toBe('Keine Anlage mit dieser Auswahl')
    expect(nichtWaehlbarSatz(3, false)).toBe('Weniger als 3 Anlagen mit dieser Auswahl und Daten im Zeitraum')
    expect(grauSatz(1, false)).toBe('Grau ist, wozu es mit der übrigen Auswahl keine Anlage mit Daten im Zeitraum gibt.')
    expect(grauSatz(3, true)).toBe('Grau ist, wozu es mit der übrigen Auswahl weniger als 3 Anlagen gibt.')
    expect(ohneDatenImZeitraum(1, 'im November 2030')).toBe('Keine Anlage dieser Auswahl hat Daten im November 2030.')
    expect(ohneDatenImZeitraum(3, 'im November 2030')).toBe('Weniger als 3 Anlagen dieser Auswahl haben Daten im November 2030.')
    const { probe } = mit(1, <Flaechen w={UNTER} />)
    expect(probe.textContent).toContain('keine Anlage')
    expect(probe.textContent).not.toContain('weniger als')
    expect(ziffern(probe.textContent)).toHaveLength(0)
  })

  it('Gegenprobe Mindestgruppe drei (gestellte Antwort): die bisherigen Sätze mit der Zahl aus dem Kopf', () => {
    expect(wenigerAls(3)).toBe('weniger als 3 Anlagen')
    expect(wenigerAls(3, BALKONKRAFTWERK)).toBe('weniger als 3 Balkonkraftwerke')
    expect(ohneAnlage(3)).toBe('mit weniger als 3 Anlagen')
    expect(fussSatz(3)).toBe('Jede gezeigte Zahl beruht auf mindestens 3 Anlagen. ')
    expect(fussSatz(null)).toBe('')
    expect(auswahlOhneWert(3)).toBe('Weniger als 3 Anlagen mit dieser Auswahl')
    expect(mindestensAnlagen(3)).toBe('mindestens 3 Anlagen')
    expect(abAnlagen(2)).toBe('ab 2 Anlagen')
    expect(meldeSatz(null, 3, 'Mai 2030')).toBe('weniger als 3 Anlagen haben den Mai 2030 gemeldet')
    expect(meldeSatz('60 von 100 Anlagen', 1, 'Mai 2030')).toBe('60 von 100 Anlagen haben den Mai 2030 gemeldet')
  })

  it('Band ab zwei Anlagen, kein Band bei einer (die Quartile kommen aus der Antwort)', () => {
    const zwei = mit(1, <Spanne w={{ status: 'ok', wert: 80.0, n: 2, q1: 75.0, q3: 85.0 }} format={lang} beschreibung="Ertrag" quartileAb={2} />)
    expect(zwei.probe.querySelector('[data-teil="band"]')).not.toBeNull()
    zwei.unmount()
    const eine = mit(1, <Spanne w={{ status: 'ok', wert: 80.0, n: 1 }} format={lang} beschreibung="Ertrag" quartileAb={2} />)
    expect(eine.probe.querySelector('[data-teil="band"]')).toBeNull()
    expect(eine.probe.querySelector('[data-teil="median"]')).not.toBeNull()
    eine.unmount()
    const ein = mit(1, <WertText w={{ status: 'ok', wert: 7.5, n: 1 }} format={kurz} />)
    expect(ein.probe.textContent?.replace(/[\u00a0\u202f]/g, ' ')).toBe('7,5 · 1 Anlage')
  })
})

describe('Säulen: Achsenmarken einer Anlagenzahl', () => {
  const saeulen = [{ schluessel: 'a', name: 'a', w: { status: 'ok', wert: 1, n: 1 } as Wert }]
  const marken = (probe: HTMLElement) => Array.from(probe.querySelectorAll('.yax span')).map((s) => s.textContent)
  it('Höchstwert eins: ganze, verschiedene Marken «2 · 1 · 0»', () => {
    const { probe } = mit(1, <Saeulen saeulen={saeulen} format={(x) => zahl(x)} beschreibung="Probe" anzahl />)
    expect(marken(probe)).toEqual(['2', '1', '0'])
  })
  it('Gegenprobe: ohne `anzahl` (Mengen wie kWh) bleibt die Achse wie bisher', () => {
    const { probe } = mit(1, <Saeulen saeulen={saeulen} format={(x) => zahl(x)} beschreibung="Probe" />)
    expect(marken(probe)[0]).toBe('1')
    expect(marken(probe)).toHaveLength(3)
  })
})

describe('Statusleiste — «vorläufig» nur nach dem Feld des Servers', () => {
  const kopf = beispiel.kopf as Kopf
  it('erscheint bei vorlaeufig: true', () => {
    render(<div data-testid="probe"><Statusleiste kopf={{ ...kopf, vorlaeufig: true }} /></div>)
    const probe = screen.getByTestId('probe')
    expect(probe.textContent).toContain('vorläufig')
    expect(probe.textContent).toContain('März 2030 · 60 von 100 Anlagen')
  })
  it('Gegenprobe: fehlt bei vorlaeufig: false, auch bei derselben Anlagenzahl', () => {
    render(<div data-testid="probe"><Statusleiste kopf={{ ...kopf, vorlaeufig: false }} /></div>)
    const probe = screen.getByTestId('probe')
    expect(probe.textContent).not.toContain('vorläufig')
    expect(probe.textContent).toContain('März 2030 · 60 von 100 Anlagen')
  })
})
