// Skala einer Lage (Schritt A5, «Anlage wie meine»): feste Grenzen, Marke für den Median, Band für die mittlere Hälfte
// (nur, wo die Antwort Quartile trägt), dazu grau die gemerkte Gruppe. Die Grenzen kommen von der Seite (je Kennzahl eine
// feste, runde Spanne) — kein Wert der Antwort dient als Rand. Hier wird nur die Lage einer Marke auf der Skala
// gezeichnet; gerechnet wird nichts.
import { lageWerte, wertSatz, useMindestgruppe } from '../wert'
import type { Wert } from '../typen'

/** Lage eines Werts auf der Skala in Prozent ihrer Breite (am Rand begrenzt). */
export function skalenLage(x: number, unten: number, oben: number): number {
  return Math.max(0, Math.min(100, ((x - unten) / (oben - unten)) * 100))
}

const p = (x: number) => `${x.toFixed(1)}%`

function Marken({ w, unten, oben, gemerkt }: { w: Wert | null | undefined; unten: number; oben: number; gemerkt?: boolean }) {
  const l = lageWerte(w)
  if (!l) return null
  const zusatz = gemerkt ? ' b2' : ''
  return (
    <>
      {l.q1 !== undefined && l.q3 !== undefined ? (
        <div className={`bd${zusatz}`} data-teil={gemerkt ? 'band-gemerkt' : 'band'}
          style={{ left: p(skalenLage(l.q1, unten, oben)), width: p(skalenLage(l.q3, unten, oben) - skalenLage(l.q1, unten, oben)) }} />
      ) : null}
      <div className={`md${zusatz}`} data-teil={gemerkt ? 'median-gemerkt' : 'median'} style={{ left: p(skalenLage(l.median, unten, oben)) }} />
    </>
  )
}

interface Props {
  w: Wert | null | undefined
  /** Die gemerkte Gruppe; `undefined`: kein Vergleich. */
  gemerkt?: Wert | null
  unten: number
  oben: number
  /** Zahl mit Einheit (Vorlesegeräte). */
  format: (x: number) => string
  /** Grenzen unter der Skala (Vorgabe: `format`). */
  achse?: (x: number) => string
  beschreibung: string
}

export function Skala({ w, gemerkt, unten, oben, format, achse = format, beschreibung }: Props) {
  const m = useMindestgruppe()
  const l = lageWerte(w)
  const satz = [
    `${beschreibung}: ${l ? `Median ${wertSatz(w, format, m)}` : wertSatz(w, format, m)}`,
    l?.q1 !== undefined && l.q3 !== undefined ? `mittlere Hälfte ${format(l.q1)} bis ${format(l.q3)}` : null,
    gemerkt !== undefined ? `gemerkte Gruppe ${wertSatz(gemerkt, format, m)}` : null,
  ].filter(Boolean).join(', ')
  return (
    <div className="skala">
      <div className="rng" role="img" aria-label={satz}>
        <div className="tr" />
        <Marken w={w} unten={unten} oben={oben} />
        {gemerkt !== undefined ? <Marken w={gemerkt} unten={unten} oben={oben} gemerkt /> : null}
      </div>
      <div className="xax"><span>{achse(unten)}</span><span>{achse(oben)}</span></div>
    </div>
  )
}
