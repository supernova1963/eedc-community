// Säulen (Verteilung, Anlagengröße, Erzeugung je Monat) wie im Mockup: je Säule eine Höhe nach dem Wert der Antwort,
// darunter die Beschriftung. Eine Säule ohne Wert (unter der Mindestgruppe) ist eine Lücke mit «weniger als 3 Anlagen»;
// eine markierte Säule (gewählte Klasse) trägt die zweite Farbe. Der Baustein setzt nur Höhen und Achsen; Zahlen und
// Zustände kommen über wert.tsx, Farben aus dz.css.
import { zahl } from '../format'
import type { Wert } from '../typen'
import { useMindestgruppe, wenigerAls, wertSatz, zahlOderLuecke } from '../wert'
import { achsenEnde, laenge, prozentText } from './Balken'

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
}

export function Saeulen({ saeulen, format, beschreibung, hoehe = 170 }: Props) {
  const m = useMindestgruppe()
  const ende = achsenEnde(Math.max(0, ...saeulen.map((s) => zahlOderLuecke(s.w) ?? 0)))
  const satz = `${beschreibung}: ${saeulen.map((s) => `${s.name} ${wertSatz(s.w, format, m)}`).join('; ')}`
  const luecken = saeulen.some((s) => zahlOderLuecke(s.w) === null)
  return (
    <div className="saeulen">
      <div className="plot">
        <div className="yax" aria-hidden="true"><span>{zahl(ende)}</span><span>{zahl(ende / 2)}</span><span>0</span></div>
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
