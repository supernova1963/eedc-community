// Lagen der Seiten «Speicher», «Wärmepumpe», «E-Mobilität» und der Kurzkarten auf «Lage» (Schritt A4): Kachel mit
// Median und Durchschnitt, Kennzeile mit dem Durchschnitt als kleiner Zeile darunter, der Satz für einen Zeitraum ohne
// Monate. Über mehrere Monate zählt jede Anlage mit ihren Monaten, eine Menge heißt «… je Monat» (Bau-Konzept §2
// Regel 20). Nur Zusammensetzungen der vorhandenen Bausteine (Zahlkachel, Kennzeile, wert.tsx) — gerechnet wird nichts.
import type { ReactNode } from 'react'

import { Kennzeile, Zahlkachel } from '../diagramme/Kachel'
import type { LinienPunkt, LinienReihe } from '../diagramme/Linie'
import { monatsKuerzel } from '../format'
import type { Groesse, Jahresgang, Wert, Zeitraum } from '../typen'
import { WertAnzahl, WertText, WertZahl, durchschnitt, zahlOderLuecke } from '../wert'

/** Unterzeile einer Lage (der Hinweis «mit jedem Monat des Zeitraums» entfällt mit Regel 20). */
export function jeAnlage(_zr: Zeitraum, was: string): string {
  return `${was}, Median der Anlagen`
}

/** Name einer Menge: über mehrere Monate das Mittel je Monat (Regel 20), «… je Monat»; im einzelnen Monat wie bisher. */
export function jeMonat(zr: Zeitraum, name: string): string {
  return zr.art === 'monat' ? name : `${name} je Monat`
}

/** Ein Zeitraum ohne Monate (die Seite hat noch keine Monatswerte): der Satz und der Weg zu «12 Monate». */
export function OhneWertJeAnlage({ zu12 }: { zu12: () => void }) {
  return (
    <div>
      <p className="big">Für diesen Zeitraum gibt es noch keine Monatswerte.</p>
      <button type="button" className="more linkknopf" onClick={zu12}>
        Einen Monat, «12 Monate» oder ein Jahr wählen — etwa «12 Monate» →
      </button>
    </div>
  )
}

interface KachelProps {
  titel: ReactNode
  /** Lage im Zeitraum (`null` ohne Monate; `vorjahr` ist bei «Gesamt» `null`). */
  g: Groesse | null
  vorjahr?: boolean
  format: (x: number) => string
  einheit?: string
}

/** Kachel einer Lage: Median groß, im Fuß der Durchschnitt und die Anlagenzahl; ohne Monate bzw. ohne Vorjahr
 *  («Gesamt») ein Strich mit dem Grund. */
export function LageKachel({ titel, g, vorjahr = false, format, einheit }: KachelProps) {
  if (g === null) {
    return <Zahlkachel titel={titel} fuss="keine Monatswerte im Zeitraum"><span className="unter">—</span></Zahlkachel>
  }
  const w = vorjahr ? g.vorjahr : g.zeitraum
  if (w === null) {
    return <Zahlkachel titel={titel} fuss="über die ganze Zeit gibt es kein Vorjahr"><span className="unter">—</span></Zahlkachel>
  }
  return <WertKachel titel={titel} w={w} format={format} einheit={einheit} />
}

/** Kachel eines Lagewerts (ohne Zeitachse, etwa die Kapazität). */
export function WertKachel({ titel, w, format, einheit }: { titel: ReactNode; w: Wert; format: (x: number) => string; einheit?: string }) {
  const d = durchschnitt(w)
  return (
    <Zahlkachel titel={titel}
      fuss={<>{zahlOderLuecke(d) !== null ? <>Durchschnitt <WertZahl w={d} format={format} /> · </> : null}<WertAnzahl w={w} /></>}>
      <WertZahl w={w} format={(x) => <>{format(x)}{einheit ? <small>{einheit}</small> : null}</>} />
    </Zahlkachel>
  )
}

/** Kennzeile «…, Median» mit Anlagenzahl, darunter der Durchschnitt als kleine Zeile (ohne Wert: «weniger als …»). */
export function MedianZeile({ name, w, format, zusatz }: { name: string; w: Wert | null; format: (x: number) => string; zusatz?: ReactNode }) {
  return (
    <>
      <Kennzeile name={`${name}, Median`} zusatz={zusatz}><WertText w={w} format={format} /></Kennzeile>
      {zahlOderLuecke(durchschnitt(w)) !== null ? (
        <div className="stat klein">
          <span>{name}, Durchschnitt</span>
          <b><WertText w={durchschnitt(w)} format={format} mitAnzahl={false} /></b>
        </div>
      ) : null}
    </>
  )
}

/** Punkte eines Jahresgangs (Form wie `jahresgang` auf «Lage»): je Monat das Jahr (`akt`) und das Vorjahr (`vor`). */
export function jahresgangPunkte(jg: Jahresgang): LinienPunkt[] {
  const nr = (monat: string) => Number(monat.slice(5, 7))
  return Array.from({ length: 12 }, (_, i) => ({
    x: monatsKuerzel(i + 1),
    titel: monatsKuerzel(i + 1),
    werte: { akt: jg.monate.find((e) => nr(e.monat) === i + 1), vor: jg.vorjahr_monate.find((e) => nr(e.monat) === i + 1) },
  }))
}

export function jahresgangReihen(jg: Jahresgang): LinienReihe[] {
  return [{ schluessel: 'akt', name: String(jg.jahr), farbe: 'akt' }, { schluessel: 'vor', name: String(jg.vorjahr), farbe: 'mute' }]
}
