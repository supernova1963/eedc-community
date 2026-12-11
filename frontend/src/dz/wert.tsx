// Die eine Stelle für die Antwortform aus backend/dz/antwort.py. Keine Fläche unterscheidet die Zustände selbst:
//
//   ok                    → Zahl mit Anlagenzahl
//   unter_mindestgruppe   → «keine Anlage» bei Mindestgruppe eins (seit Schritt A5b), sonst «weniger als 3 Anlagen» —
//                           die Zahl aus `kopf.mindestgruppe`; ohne Wert
//   zusammengelegt        → Zahl mit Anlagenzahl und dem Namen der zusammengelegten Klasse (ganze Spanne)
//   uebrige               → Zahl mit Anlagenzahl und dem Wort «übrige»
//
// Diagramme bekommen von hier eine Zahl oder eine Lücke (`zahlOderLuecke`), die Spanne Median und Quartile
// (`lageWerte`) — beides nur, wenn die Antwort den Wert trägt. Die Oberfläche prüft nirgends selbst die Mindestgruppe.
//
// Hier stehen auch die Sätze, die die Mindestgruppe nennen (Schritt A5b, «ein Ort für die Sätze»): jede Seite bildet sie
// über diese Funktionen aus `kopf.mindestgruppe`, damit sie bei jeder Schwelle stimmen — bei eins «keine Anlage» bzw.
// «ohne Anlage», sonst «weniger als 3 Anlagen». Keine Seite schreibt die Zahl selbst.
import { createContext, useContext, type ReactNode } from 'react'

import { anlagen, zahl } from './format'
import type { Gezeigt, Wert } from './typen'

/** Mindestgruppe aus dem Kopf der Antwort. Ohne Antwort ist sie unbekannt (`null`). */
export const MindestgruppeKontext = createContext<number | null>(null)
/** Name der gewählten Größenklasse, wenn sie zusammengelegt ist (etwa «über 30 kWp»). */
export const GruppennameKontext = createContext<string | null>(null)

function gezeigt(w: Wert | null | undefined): w is Gezeigt {
  return !!w && w.status !== 'unter_mindestgruppe'
}

/** Zahl für ein Diagramm; `null` ist eine Lücke (unter der Mindestgruppe oder nicht in der Antwort). */
export function zahlOderLuecke(w: Wert | null | undefined): number | null {
  return gezeigt(w) ? w.wert : null
}

/** Der Durchschnitt einer Lage als eigener Wert (dieselbe Anlagenzahl, derselbe Status) — nur, was die Antwort trägt. */
export function durchschnitt(w: Wert | null | undefined): Wert | null {
  if (!gezeigt(w)) return w ?? null
  return typeof w.mittelwert === 'number' ? { status: w.status, wert: w.mittelwert, n: w.n } : null
}

/** Median und, wenn die Antwort sie trägt, die Quartile. */
export function lageWerte(w: Wert | null | undefined): { median: number; q1?: number; q3?: number } | null {
  if (!gezeigt(w)) return null
  return typeof w.q1 === 'number' && typeof w.q3 === 'number' ? { median: w.wert, q1: w.q1, q3: w.q3 } : { median: w.wert }
}

/** Zahl der Anlagen der Gruppe (`von`, Ausstattung), sofern ein gezeigter Wert sie trägt. */
export function vonAnlagen(werte: (Wert | null | undefined)[]): number | null {
  for (const w of werte) if (gezeigt(w) && typeof w.von === 'number') return w.von
  return null
}

/** Gezählte Monate einer Summe aus Monatswerten (`monate_gezaehlt`, `erster_monat`). */
export function gezaehlteMonate(w: Wert | null | undefined): { monate: number; erster: string } | null {
  if (!gezeigt(w) || typeof w.monate_gezaehlt !== 'number' || !w.erster_monat) return null
  return { monate: w.monate_gezaehlt, erster: w.erster_monat }
}

export function useMindestgruppe(): number | null {
  return useContext(MindestgruppeKontext)
}

/** Ein Gegenstand, den ein Satz zählt: Einzahl mit «kein»/«keine» und Mehrzahl. */
export interface Wort {
  kein: string
  mehrzahl: string
}

export const ANLAGE: Wort = { kein: 'keine Anlage', mehrzahl: 'Anlagen' }
export const BALKONKRAFTWERK: Wort = { kein: 'kein Balkonkraftwerk', mehrzahl: 'Balkonkraftwerke' }

/** Satz für einen Wert unter der Mindestgruppe: «keine Anlage» (Mindestgruppe eins) oder «weniger als 3 Anlagen». */
export function wenigerAls(mindestgruppe: number | null, wort: Wort = ANLAGE): string {
  if (mindestgruppe === null) return `zu wenige ${wort.mehrzahl}`
  return mindestgruppe <= 1 ? wort.kein : `weniger als ${mindestgruppe} ${wort.mehrzahl}`
}

/** Im Satz hinter einem Gegenstand: «ohne Anlage» (Mindestgruppe eins) oder «mit weniger als 3 Anlagen» — etwa «Ein Monat
 *  ohne Anlage bleibt eine Lücke in der Linie». */
export function ohneAnlage(mindestgruppe: number | null): string {
  if (mindestgruppe === null) return 'mit zu wenigen Anlagen'
  return mindestgruppe <= 1 ? 'ohne Anlage' : `mit weniger als ${mindestgruppe} Anlagen`
}

/** «ab einer Anlage» oder «ab 3 Anlagen». */
export function abAnlagen(anzahl: number): string {
  return anzahl <= 1 ? 'ab einer Anlage' : `ab ${anzahl} Anlagen`
}

/** «mindestens einer Anlage» oder «mindestens 3 Anlagen» (im Satz nach «mit»). */
export function mindestensAnlagen(mindestgruppe: number | null): string {
  if (mindestgruppe === null || mindestgruppe <= 1) return 'mindestens einer Anlage'
  return `mindestens ${mindestgruppe} Anlagen`
}

/** Satz für Vorlesegeräte am Meldestand: «60 von 100 Anlagen haben den November 2026 gemeldet» — ohne Zahl «Keine Anlage
 *  hat …» bzw. «weniger als 3 Anlagen haben …». */
export function meldeSatz(anzahlText: string | null, mindestgruppe: number | null, monat: string): string {
  if (anzahlText !== null) return `${anzahlText} haben den ${monat} gemeldet`
  if (mindestgruppe !== null && mindestgruppe <= 1) return `Keine Anlage hat den ${monat} gemeldet`
  return `${wenigerAls(mindestgruppe)} haben den ${monat} gemeldet`
}

/** Satz im Fuß der Seite (Entwurf, Bau-Konzept §2 Regel 10); leer ohne Antwort. */
export function fussSatz(mindestgruppe: number | null): string {
  if (mindestgruppe === null) return ''
  return mindestgruppe <= 1
    ? 'Jede Zahl nennt, auf wie vielen Anlagen sie beruht — manchmal ist es eine einzige. '
    : `Jede gezeigte Zahl beruht auf mindestens ${mindestgruppe} Anlagen. `
}

/** Satz, wenn die gewählte Region und Größe zusammen keinen Wert tragen («Lage», «Photovoltaik»). */
export function auswahlOhneWert(mindestgruppe: number | null): string {
  if (mindestgruppe === null) return 'Zu wenige Anlagen mit dieser Auswahl'
  return mindestgruppe <= 1 ? 'Keine Anlage mit dieser Auswahl' : `Weniger als ${mindestgruppe} Anlagen mit dieser Auswahl`
}

/** «Lage»: die Auswahl hat Anlagen, aber im Zeitraum trägt keine den Ertrag (`zeitraumText`, etwa «im November 2026»). */
export function ohneDatenImZeitraum(mindestgruppe: number | null, zeitraum: string): string {
  if (mindestgruppe !== null && mindestgruppe <= 1) return `Keine Anlage dieser Auswahl hat Daten ${zeitraum}.`
  return `${mindestgruppe === null ? 'Zu wenige' : `Weniger als ${mindestgruppe}`} Anlagen dieser Auswahl haben Daten ${zeitraum}.`
}

/** Rechner, nicht wählbarer Wert (Schritt A6, Gernot 11.12.2026: «Ausgrauen»): Titel und Satz für Vorlesegeräte — «Keine
 *  Anlage mit dieser Auswahl und Daten im Zeitraum»; bei «Gesamt» (gezählt an den Stammdaten) ohne «und Daten im
 *  Zeitraum». */
export function nichtWaehlbarSatz(mindestgruppe: number | null, gesamt: boolean): string {
  return `${auswahlOhneWert(mindestgruppe)}${gesamt ? '' : ' und Daten im Zeitraum'}`
}

/** Rechner, Erklärtext unter den Merkmalen: was grau ist. */
export function grauSatz(mindestgruppe: number | null, gesamt: boolean): string {
  const wer = mindestgruppe !== null && mindestgruppe <= 1 ? 'keine Anlage' : wenigerAls(mindestgruppe)
  return `Grau ist, wozu es mit der übrigen Auswahl ${wer}${gesamt ? '' : ' mit Daten im Zeitraum'} gibt.`
}

/** Rechner, Restfall (die Antwort hat Merkmale weggelassen oder die Klasse verbreitert): die große Zahl der Anlagen mit
 *  genau diesen Merkmalen — «0» bei Mindestgruppe eins, sonst «weniger als 3». Keine gezählte Zahl der Oberfläche: sie
 *  folgt allein aus `kopf.mindestgruppe` (der Server erweitert erst unter der Mindestgruppe). */
export function restfallZahl(mindestgruppe: number | null): string {
  if (mindestgruppe === null) return '—'
  return mindestgruppe <= 1 ? '0' : `weniger als ${mindestgruppe}`
}

// ── Schwellen-Sätze der Seiten «Daten und Methode» und «Datenschutz» (Schritt A7) ───────────────────────────────────
// Jeder Satz entsteht aus `kopf.mindestgruppe` und `kopf.quartile_ab`. Bei «ab einer Anlage, Band ab zwei» ist es der
// Wortlaut der Texte; bei einer anderen Schwelle nennt kein Satz mehr den Wert einer einzelnen Anlage; ohne Antwort
// (`null`) steht eine Fassung ohne Zahl.

/** Die zwei Schwellen aus dem Kopf einer Antwort — oder `null` ohne Antwort. */
export interface Schwellen {
  mindestgruppe: number
  quartile_ab: number
}

function abZahl(n: number): string {
  return n <= 1 ? 'ab einer Anlage' : n === 2 ? 'ab zwei Anlagen' : `ab ${n} Anlagen`
}

function eineAnlage(s: Schwellen | null): boolean {
  return s !== null && s.mindestgruppe <= 1
}

/** «Daten und Methode», Grundsatz 2: wann eine Zahl und wann die «mittlere Hälfte» erscheint. */
export function grundsatzSchwelle(s: Schwellen | null): string {
  if (s === null) return 'Eine Zahl erscheint erst, wenn genug Anlagen sie tragen; die «mittlere Hälfte» braucht mehr Anlagen als die Zahl.'
  const zahl = eineAnlage(s) ? 'Eine Zahl erscheint, sobald eine Anlage sie trägt' : `Eine Zahl erscheint ${abZahl(s.mindestgruppe)}`
  const einzeln = eineAnlage(s)
    ? ' Manche Werte sind deshalb der Wert einer einzelnen Anlage — ohne Namen und ohne Adresse, mit Bundesland und Größenklasse.'
    : ''
  return `${zahl}; die «mittlere Hälfte» ${abZahl(s.quartile_ab)}.${einzeln}`
}

/** «Daten und Methode», Grenzen: der erste Satz zu einzelnen Anlagen. */
export function grenzeEinzelneAnlage(s: Schwellen | null): string {
  if (s === null) return 'Eine Zahl kann auf sehr wenigen Anlagen beruhen.'
  return eineAnlage(s) ? 'Hat eine Gruppe nur eine Anlage, ist die gezeigte Zahl ihr Wert.'
    : `Eine Gruppe zeigt eine Zahl erst ${abZahl(s.mindestgruppe)}.`
}

/** «Daten und Methode», Grenzen: der Satz zu Zahlen, die man gegeneinander rechnet («auch sonst» nur bei einer Anlage). */
export function grenzeGegeneinander(s: Schwellen | null): string {
  return `Wer Zahlen verschiedener Gruppen oder verschiedener Tage gegeneinander rechnet, kann ${eineAnlage(s) || s === null ? 'auch sonst' : 'trotzdem'} auf den Wert einer einzelnen Anlage kommen.`
}

/** «Daten und Methode», Offene Daten: wie klein eine Zeile sein kann. */
export function offeneDatenSchwelle(s: Schwellen | null): string {
  if (s === null) return 'Zeilen aus wenigen Anlagen kommen vor.'
  return eineAnlage(s) ? 'Zeilen aus einer einzigen Anlage kommen vor.' : `Jede Zeile beruht auf mindestens ${s.mindestgruppe} Anlagen.`
}

/** «Datenschutz», Kasten: was öffentlich ist. */
export function datenschutzKasten(s: Schwellen | null): string {
  if (eineAnlage(s)) {
    return 'Die Auswertungen sind öffentlich. Dabei können Werte einer einzelnen Anlage erscheinen — ohne Namen und Adresse, mit Bundesland und Größenklasse.'
  }
  if (s === null) return 'Die Auswertungen sind öffentlich; jede Zahl nennt, auf wie vielen Anlagen sie beruht.'
  return `Die Auswertungen sind öffentlich. Jede gezeigte Zahl beruht auf mindestens ${s.mindestgruppe} Anlagen.`
}

/** «Datenschutz», 3.3: ab wann eine Zahl erscheint und was das für eine Gruppe aus einer Anlage heißt. */
export function datenschutzAuswertung(s: Schwellen | null): string {
  if (eineAnlage(s)) {
    return 'Eine Zahl erscheint, sobald eine Anlage sie trägt. Besteht eine Gruppe — etwa ein Bundesland in einem Monat — aus einer einzigen Anlage, ist die gezeigte Zahl der Wert dieser Anlage.'
  }
  if (s === null) return 'Jede Zahl nennt, auf wie vielen Anlagen sie beruht.'
  return `Eine Zahl erscheint erst, wenn mindestens ${s.mindestgruppe} Anlagen sie tragen.`
}

/** Öffentliche Reihe (Schritt A6): Satz an jeder Fläche der Reihe, solange die Quelle nichts gespeichert hat. */
export const REIHE_FEHLT = 'Die Reihe des Deutschen Wetterdienstes liegt noch nicht vor.'

/** Öffentliche Reihe: Satz für eine Region ohne Reihe (Österreich, Schweiz, ohne Zuordnung). */
export function ohneReiheSatz(name: string): string {
  return `Für ${name} führt der Deutsche Wetterdienst keine Reihe.`
}

/** Öffentliche Reihe: Fußnote zu den gemeinsamen Reihen und zu den Regionen ohne Reihe. */
export const GEMEINSAME_REIHEN = 'Berlin führt der Wetterdienst mit Brandenburg, Hamburg und Bremen mit Niedersachsen; für Österreich und die Schweiz gibt es diese Reihe nicht.'

/** Rechner: Satz für eine Vergleichsgruppe aus einer Anlage (die Zahl kommt aus der Antwort). */
export const EINZELNE_ANLAGE = 'Die Vergleichsgruppe ist eine einzelne Anlage.'

/** Rechner: Satz, wenn kein Merkmal wegfällt und die Gruppe mehr als eine Anlage hat. */
export const GENUG_ANLAGEN = 'Genug Anlagen für alle gewählten Merkmale. Je kleiner die Gruppe, desto breiter die Spanne.'

function Zusatz({ w }: { w: Gezeigt }) {
  const gruppe = useContext(GruppennameKontext)
  if (w.status === 'uebrige') {
    return (
      <span className="wst" title="Die gewählte Gruppe steht hier mit anderen kleinen Gruppen in der Zeile «übrige».">
        übrige
      </span>
    )
  }
  if (w.status === 'zusammengelegt') {
    return (
      <span className="wst" title="Die Klasse ist mit ihren Nachbarn zusammengelegt, damit sie mindestens die Mindestgruppe erreicht.">
        {gruppe ?? 'zusammengelegt'}
      </span>
    )
  }
  return null
}

interface Props {
  w: Wert | null | undefined
  /** Formatierte Zahl aus dem Wert (Einheit, Stellen). */
  format: (x: number) => ReactNode
}

/** Nur die Zahl (mit «übrige» oder Klassenname) — oder «keine Anlage» bzw. «weniger als 3 Anlagen». */
export function WertZahl({ w, format }: Props) {
  const m = useMindestgruppe()
  if (!gezeigt(w)) return <span className="unter">{wenigerAls(m)}</span>
  return (
    <>
      <span className="zahl">{format(w.wert)}</span>
      <Zusatz w={w} />
    </>
  )
}

/** Nur die Anlagenzahl («60 Anlagen») — leer unter der Mindestgruppe. */
export function WertAnzahl({ w }: { w: Wert | null | undefined }) {
  if (!gezeigt(w)) return null
  return <span className="anz">{anlagen(w.n)}</span>
}

/** Nur die Anlagenzahl als Zahl (Spalte «Anl.») — leer unter der Mindestgruppe. */
export function WertN({ w }: { w: Wert | null | undefined }) {
  if (!gezeigt(w)) return null
  return <>{zahl(w.n)}</>
}

/** Zahl mit Anlagenzahl — die gewöhnliche Anzeige eines Werts. */
export function WertText({ w, format, mitAnzahl = true }: Props & { mitAnzahl?: boolean }) {
  return (
    <span className="wert">
      <WertZahl w={w} format={format} />
      {mitAnzahl && gezeigt(w) ? <span className="anz-sep"> · </span> : null}
      {mitAnzahl ? <WertAnzahl w={w} /> : null}
    </span>
  )
}

/** Text für Vorlesegeräte und Tooltips. */
export function wertSatz(w: Wert | null | undefined, format: (x: number) => string, mindestgruppe: number | null): string {
  if (!gezeigt(w)) return wenigerAls(mindestgruppe)
  const zusatz = w.status === 'uebrige' ? ' (übrige)' : w.status === 'zusammengelegt' ? ' (zusammengelegt)' : ''
  return `${format(w.wert)}${zusatz}, ${anlagen(w.n)}`
}
