// Die eine Stelle für die Angabe der öffentlichen Reihe (Schritt A6): Quellenzeile an jeder Fläche mit Werten der Reihe,
// der Satz, solange die Quelle nichts gespeichert hat, und der Satz für eine Region ohne Reihe. Name, Lizenz, Adresse und
// Stand kommen aus `quelle` der Antwort; der Verweis ist ein gewöhnlicher Link (die Seite lädt nichts von fremden Servern).
// Seit Schritt A7 nach den Vorgaben des Wetterdienstes für veränderte Daten drei Fassungen (Entscheid Gernot 11.12.2026):
//   abgeleitet 'Prozent'                 «Datenbasis: Deutscher Wetterdienst, Gebietsmittel; Prozent des Mittels daraus
//                                        berechnet · CC BY 4.0 · Stand TT.MM.JJJJ»
//   abgeleitet 'Prozent und Abweichung'  «Datenbasis: …; Prozent des Mittels und Abweichung daraus berechnet · …»
//                                        (jede Fläche, die eine Abweichung zeigt)
//   abgeleitet null                      «Quelle: Deutscher Wetterdienst, Gebietsmittel · CC BY 4.0 · Stand TT.MM.JJJJ»
import { datum } from '../format'
import { regionsname } from '../regionen'
import type { Quelle } from '../typen'
import { REIHE_FEHLT, ohneReiheSatz } from '../wert'

/** Name einer Region im Satz «Für … führt der Deutsche Wetterdienst keine Reihe.» */
export function regionImSatz(r: string): string {
  return r === 'XX' ? 'Anlagen ohne Zuordnung' : regionsname(r)
}

/** Satz statt der Werte der Reihe — oder `null`, wenn die Reihe Werte tragen kann. */
export function reiheSatz(quelle: Quelle, ohneReihe: string | null): string | null {
  if (quelle.status !== 'ok') return REIHE_FEHLT
  if (ohneReihe !== null) return ohneReiheSatz(regionImSatz(ohneReihe))
  return null
}

/** Der Satz als Hinweis über einer Fläche (oder nichts). */
export function ReiheHinweis({ quelle, ohneReihe = null }: { quelle: Quelle; ohneReihe?: string | null }) {
  const satz = reiheSatz(quelle, ohneReihe)
  return satz ? <p className="note reihe-hinweis" role="status">{satz}</p> : null
}

/** Was eine Fläche aus der Reihe berechnet zeigt — oder `null`, wenn sie nur Werte der Reihe zeigt. */
export type Abgeleitet = 'Prozent' | 'Prozent und Abweichung' | null

const DARAUS_BERECHNET: Record<Exclude<Abgeleitet, null>, string> = {
  'Prozent': 'Prozent des Mittels daraus berechnet',
  'Prozent und Abweichung': 'Prozent des Mittels und Abweichung daraus berechnet',
}

/** Quellenzeile unter einer Fläche mit Werten der Reihe; ohne gespeicherte Werte nichts (dann steht `REIHE_FEHLT`). */
export function Quellenzeile({ quelle, abgeleitet = 'Prozent und Abweichung' }: { quelle: Quelle; abgeleitet?: Abgeleitet }) {
  if (quelle.status !== 'ok' || !quelle.stand) return null
  const verweis = <a href={quelle.adresse} rel="noopener noreferrer">{quelle.name}, Gebietsmittel</a>
  return (
    <p className="fn quelle">
      {abgeleitet ? <>Datenbasis: {verweis}; {DARAUS_BERECHNET[abgeleitet]}</> : <>Quelle: {verweis}</>}
      {' '}· {quelle.lizenz} · Stand {datum(quelle.stand)}
    </p>
  )
}
