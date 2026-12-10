// Die eine Stelle für die Antwortform aus backend/dz/antwort.py. Keine Fläche unterscheidet die Zustände selbst:
//
//   ok                    → Zahl mit Anlagenzahl
//   unter_mindestgruppe   → «weniger als 3 Anlagen» (die Zahl aus `kopf.mindestgruppe`), ohne Wert
//   zusammengelegt        → Zahl mit Anlagenzahl und dem Namen der zusammengelegten Klasse (ganze Spanne)
//   uebrige               → Zahl mit Anlagenzahl und dem Wort «übrige»
//
// Diagramme bekommen von hier eine Zahl oder eine Lücke (`zahlOderLuecke`), die Spanne Median und Quartile
// (`lageWerte`) — beides nur, wenn die Antwort den Wert trägt. Die Oberfläche prüft nirgends selbst die Mindestgruppe.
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

/** Satz für einen Wert unter der Mindestgruppe. */
export function wenigerAls(mindestgruppe: number | null): string {
  return mindestgruppe === null ? 'zu wenige Anlagen' : `weniger als ${mindestgruppe} Anlagen`
}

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

/** Nur die Zahl (mit «übrige» oder Klassenname) — oder «weniger als 3 Anlagen». */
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
