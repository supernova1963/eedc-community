// Säulen (Verteilung, Anlagengröße, Erzeugung je Monat) wie im Mockup: je Säule eine Höhe nach dem Wert der Antwort,
// darunter die Beschriftung. Eine Säule ohne Wert (unter der Mindestgruppe) ist eine Lücke mit «keine Anlage» bzw. «weniger
// als 3 Anlagen» (`wert.tsx`);
// eine markierte Säule (gewählte Klasse) trägt die zweite Farbe. Der Baustein setzt nur Höhen und Achsen; Zahlen und
// Zustände kommen über wert.tsx, Farben aus dz.css.
import { achse } from '../format'
import type { Wert } from '../typen'
import { useMindestgruppe, wenigerAls, wertSatz, zahlOderLuecke } from '../wert'
import { achsenEnde, achsenEndeAnzahl, laenge, prozentText } from './Balken'

export interface Saeule {
  schluessel: string
  /** Beschriftung unter der Säule. */
  name: string
  w: Wert | null | undefined
  markiert?: boolean
}

interface Props {
  saeulen: Saeule[]
  /** Zahl mit Einheit für Tooltip und Vorlesegeräte. */
  format: (x: number) => string
  beschreibung: string
  hoehe?: number
  /** Die Werte sind Anlagenzahlen: Achsenmarken ganze, verschiedene Zahlen (`achsenEndeAnzahl`). */
  anzahl?: boolean
}

export function Saeulen({ saeulen, format, beschreibung, hoehe = 170, anzahl = false }: Props) {
  const m = useMindestgruppe()
  const groesster = Math.max(0, ...saeulen.map((s) => zahlOderLuecke(s.w) ?? 0))
  const ende = anzahl ? achsenEndeAnzahl(groesster) : achsenEnde(groesster)
  const satz = `${beschreibung}: ${saeulen.map((s) => `${s.name} ${wertSatz(s.w, format, m)}`).join('; ')}`
  const luecken = saeulen.some((s) => zahlOderLuecke(s.w) === null)
  return (
    <div className="saeulen">
      <div className="plot">
        <div className="yax" aria-hidden="true"><span>{achse(ende)}</span><span>{achse(ende / 2)}</span><span>0</span></div>
        <div className="cols" style={{ height: hoehe }} role="img" aria-label={satz}>
          {saeulen.map((s) => {
            const x = zahlOderLuecke(s.w)
            const titel = `${s.name}: ${wertSatz(s.w, format, m)}`
            return (
              <div key={s.schluessel} className={`col${s.markiert ? ' markiert' : ''}${x === null ? ' luecke' : ''}`}
                title={titel} data-markiert={s.markiert ? 'ja' : undefined}>
                {x === null
                  ? <span className="vh">{s.name}: {wenigerAls(m)}</span>
                  : <div className="colbar" style={{ height: prozentText(laenge(x, ende)) }} />}
              </div>
            )
          })}
        </div>
        <div />
        <div className="xax even" aria-hidden="true">{saeulen.map((s) => <span key={s.schluessel}>{s.name}</span>)}</div>
      </div>
      {luecken ? <p className="fn">Säulen ohne Balken: {wenigerAls(m)}.</p> : null}
    </div>
  )
}
