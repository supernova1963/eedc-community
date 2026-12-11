// Kachelkarte der Länder (Schritt A6, nach Main.dc.html): je Land eine Kachel an fester Stelle mit Kürzel und Prozent des
// Mittels 1991–2020 (seit Schritt A7: Zahl und Farbe sagen dasselbe); der Titel der Kachel nennt Land, Stunden und
// Prozent. Die Farbe folgt dem Prozent des Mittels in sieben festen Stufen um 100 (Farben als Variablen in dz.css, hier
// nur die Stufe als Klasse). Ein Kürzel, das die Antwort nicht nennt, hat keine Reihe des Wetterdienstes und zeigt «·».
// Die gewählte Region ist markiert. Gerechnet und gerundet wird nichts: Stunden (eine Stelle) und Prozent (ganz) kommen
// so aus der Antwort.
import { zahl } from '../format'
import { regionsname } from '../regionen'

/** Lage der Kacheln, Zeile für Zeile in fünf Spalten (`null`: leer) — wie im Mockup. */
const KARTE: (string | null)[] = [
  null, null, 'SH', 'MV', null,
  null, 'HB', 'HH', 'BB', 'BE',
  'NW', 'NI', 'ST', 'SN', null,
  'RP', 'HE', 'TH', null, null,
  'SL', 'BW', 'BY', null, null,
  null, 'CH', 'AT', null, null,
]

/** Obere Grenzen der Stufen 0 … 5 in Prozent des Mittels (Stufe 6 darüber); «95 bis 105» ist die Mitte um 100. */
const STUFEN: [number, boolean][] = [[70, false], [85, false], [95, false], [105, true], [115, true], [130, true]]

function stufe(x: number): number {
  const i = STUFEN.findIndex(([grenze, einschliesslich]) => (einschliesslich ? x <= grenze : x < grenze))
  return i === -1 ? STUFEN.length : i
}

export interface KartenWert {
  stunden: number
  prozent: number
}

interface Props {
  /** Je Kürzel mit Reihe der Wert, `null` ohne Wert der Reihe im Zeitraum. Fehlt ein Kürzel: keine Reihe. */
  werte: Map<string, KartenWert | null>
  markiert: string | null
  /** Zeitraum im Titel der Kachel, etwa «im März 2030». */
  zeitraum: string
  beschreibung: string
}

export function Kachelkarte({ werte, markiert, zeitraum, beschreibung }: Props) {
  return (
    <div className="kachelkarte">
      <div className="tm" role="img" aria-label={beschreibung}>
        {KARTE.map((code, i) => {
          if (code === null) return <div key={`leer-${i}`} className="tc tc-leer" />
          const name = regionsname(code)
          const an = code === markiert ? ' markiert' : ''
          if (!werte.has(code)) {
            return (
              <div key={code} className={`tc ohne${an}`} data-region={code} title={`${name}: keine Reihe des Wetterdienstes`}>
                <span>{code}</span><b>·</b>
              </div>
            )
          }
          const w = werte.get(code) ?? null
          if (w === null) {
            return (
              <div key={code} className={`tc leer${an}`} data-region={code} title={`${name}: kein Wert der Reihe ${zeitraum}`}>
                <span>{code}</span><b>–</b>
              </div>
            )
          }
          return (
            <div key={code} className={`tc s${stufe(w.prozent)}${an}`} data-region={code}
              title={`${name}: ${zahl(w.stunden, 1)} Stunden, ${zahl(w.prozent)} % des Mittels 1991–2020`}>
              <span>{code}</span><b>{zahl(w.prozent)}</b>
            </div>
          )
        })}
      </div>
      <div className="ramp" aria-hidden="true">
        <span>unter</span>
        <div>{Array.from({ length: 7 }, (_, i) => <i key={i} className={`s${i}`} />)}</div>
        <span>über dem Mittel</span>
        <span className="ramp-mitte">· keine Reihe des Wetterdienstes</span>
      </div>
    </div>
  )
}
