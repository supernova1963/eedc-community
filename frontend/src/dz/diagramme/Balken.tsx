// Rangbalken (Zeile mit Name, Balken, Wert, Anlagenzahl) · Messbalken (Meldestand) · Spanne (Quartile als Band, Median
// als Marke). Die Bausteine setzen nur Balkenlängen und Achsen; Zahlen und Zustände kommen über wert.tsx.
import type { ReactNode } from 'react'

import { anlagen, zahl } from '../format'
import type { Wert } from '../typen'
import { WertAnzahl, WertN, WertZahl, lageWerte, meldeSatz, useMindestgruppe, wertSatz, zahlOderLuecke } from '../wert'

/** Obere Grenze einer Achse ab 0: die nächste «runde» Zahl über dem größten Wert. */
export function achsenEnde(groesster: number): number {
  if (!(groesster > 0)) return 1
  const stufe = 10 ** Math.floor(Math.log10(groesster))
  for (const f of [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) {
    if (f * stufe >= groesster) return f * stufe
  }
  return 10 * stufe
}

/** Achsenende für Anlagenzahlen: eine gerade ganze Zahl ab zwei, damit die drei Marken (Ende, Hälfte, 0) ganze,
 *  verschiedene Zahlen sind («2 · 1 · 0» statt «1 · 1 · 0»). */
export function achsenEndeAnzahl(groesster: number): number {
  const ende = Math.ceil(achsenEnde(groesster))
  return Math.max(2, ende % 2 ? ende + 1 : ende)
}

/** Länge eines Balkens in Prozent der Achse. */
export function laenge(x: number | null, ende: number): number {
  return x === null ? 0 : Math.max(0, Math.min(100, (x / ende) * 100))
}

export const prozentText = (p: number) => `${p.toFixed(1)}%`

export interface RangZeile {
  schluessel: string
  name: string
  w: Wert
  /** Zeile «übrige»: gedämpfte Farbe; der Name trägt das Wort schon, die Wertespalte zeigt nur die Zahl */
  gedaempft?: boolean
  /** hervorgehoben (gewählte Gruppe) */
  hervor?: boolean
}

interface RangProps {
  zeilen: RangZeile[]
  /** Zahl ohne Einheit für die Wertespalte. */
  format: (x: number) => string
  /** Zahl mit Einheit für Vorlesegeräte. */
  formatLang: (x: number) => string
  /** Kopf der Wertespalte, etwa «kWh/kWp». */
  einheit: string
  beschreibung: string
  /** Feste Achse (etwa 100 für Anteile); sonst bis zur runden Zahl über dem größten Wert. */
  achse?: number
  /** Der Wert jeder Zeile ist selbst eine Anlagenzahl (`antwort.anzahl`): eine Zahlenspalte, keine Spalte «Anl.» daneben. */
  wertIstAnzahl?: boolean
}

export function Rangbalken({ zeilen, format, formatLang, einheit, beschreibung, achse, wertIstAnzahl = false }: RangProps) {
  const m = useMindestgruppe()
  const ende = achse ?? achsenEnde(Math.max(0, ...zeilen.map((z) => zahlOderLuecke(z.w) ?? 0)))
  const satz = `${beschreibung}: ${zeilen.map((z) => `${z.name} ${wertSatz(z.w, formatLang, m)}`).join('; ')}`
  return (
    <div className={wertIstAnzahl ? 'hrows eine-zahl' : 'hrows'} role="img" aria-label={satz}>
      <div className="hrow hhead" aria-hidden="true">
        <span />
        <span />
        <span className="v">{einheit}</span>
        {wertIstAnzahl ? null : <span className="n">Anl.</span>}
      </div>
      {zeilen.map((z) => {
        const x = zahlOderLuecke(z.w)
        return (
          <div className={`hrow${z.hervor ? ' hervor' : ''}${z.gedaempft ? ' rest' : ''}`} key={z.schluessel} aria-hidden="true">
            <span className="nm" title={z.name}>{z.name}</span>
            {x === null ? (
              <span className="htrack unter-zeile"><WertZahl w={z.w} format={format} /></span>
            ) : (
              <div className="htrack">
                <div className={`hbar${z.gedaempft ? ' mute' : ''}`} style={{ width: prozentText(laenge(x, ende)) }} />
              </div>
            )}
            <span className="v">{x === null ? null : <WertZahl w={z.w} format={format} />}</span>
            {wertIstAnzahl ? null : <span className="n"><WertN w={z.w} /></span>}
          </div>
        )
      })}
    </div>
  )
}

interface MessProps {
  /** «Meldestand November 2026» */
  titel: ReactNode
  /** Anlagen mit Daten im Monat (Eintrag aus `anlagen_mit_daten`). */
  w: Wert | undefined
  /** Anlagen der Gruppe; ohne Angabe nur die Zahl der meldenden Anlagen. */
  von: number | null
  /** Monat im Satz für Vorlesegeräte: «… haben den November 2026 gemeldet». */
  monat: string
  zusatz?: ReactNode
}

export function Messbalken({ titel, w, von, monat, zusatz }: MessProps) {
  const m = useMindestgruppe()
  const x = zahlOderLuecke(w)
  const text = x === null ? null : von !== null ? `${zahl(x)} von ${anlagen(von)}` : anlagen(x)
  const satz = meldeSatz(text, m, monat)
  const fuellung = von !== null ? laenge(x, von) : x === null ? 0 : 100
  return (
    <div className="mess">
      <div className="mess-kopf">
        <span>{titel}{zusatz}</span>
        <span>{text ?? <WertZahl w={w} format={(v) => zahl(v)} />}</span>
      </div>
      <div className="meter" role="img" aria-label={satz}>
        <div style={{ width: prozentText(fuellung) }} />
      </div>
    </div>
  )
}

interface SpannenProps {
  w: Wert | null | undefined
  /** Zahl mit Einheit. */
  format: (x: number) => string
  beschreibung: string
  /** Ab wie vielen Anlagen die Antwort Quartile trägt (Kopf der Antwort). */
  quartileAb: number | null
}

/** Quartile als Band mit dem Median als Marke; trägt die Antwort keine Quartile, steht nur die Marke. */
export function Spanne({ w, format, beschreibung, quartileAb }: SpannenProps) {
  const l = lageWerte(w)
  if (!l) return null
  const ende = achsenEnde((l.q3 ?? l.median) * 1.15)
  const band = l.q1 !== undefined && l.q3 !== undefined ? { von: laenge(l.q1, ende), bis: laenge(l.q3, ende) } : null
  const satz = band
    ? `${beschreibung}: Median ${format(l.median)}, mittlere Hälfte der Anlagen ${format(l.q1!)} bis ${format(l.q3!)}`
    : `${beschreibung}: Median ${format(l.median)}`
  return (
    <div className="spanne">
      <div className="rng" role="img" aria-label={satz}>
        <div className="tr" />
        {band ? (
          <div className="bd" data-teil="band" style={{ left: prozentText(band.von), width: prozentText(band.bis - band.von) }} />
        ) : null}
        <div className="md" data-teil="median" style={{ left: prozentText(laenge(l.median, ende)) }} />
      </div>
      <p className="fn">
        {band ? (
          <>Mittlere Hälfte der Anlagen: {format(l.q1!)} bis {format(l.q3!)}</>
        ) : (
          <>Die Spanne zeigt die Seite ab {quartileAb ?? 'mehr'} Anlagen</>
        )}
        <span className="anz-sep"> · </span>
        <WertAnzahl w={w} />
      </p>
    </div>
  )
}
