import { render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { describe, expect, it } from 'vitest'

import { Messbalken, Rangbalken, Spanne } from './diagramme/Balken'
import { Kennzeile, Zahlkachel } from './diagramme/Kachel'
import { mitEinheit, zahl } from './format'
import { Statusleiste } from './teile/Statusleiste'
import type { Kopf, Wert } from './typen'
import { GruppennameKontext, MindestgruppeKontext, WertText, WertZahl } from './wert'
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
