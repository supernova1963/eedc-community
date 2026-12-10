// Lagen der Seiten «Speicher», «Wärmepumpe», «E-Mobilität» und der Kurzkarten auf «Lage» (Schritt A4): Kachel mit
// Median und Durchschnitt, Kennzeile mit dem Durchschnitt als kleiner Zeile darunter, der Satz zu «Gesamt». Nur
// Zusammensetzungen der vorhandenen Bausteine (Zahlkachel, Kennzeile, wert.tsx) — gerechnet wird nichts.
import type { ReactNode } from 'react'

import { Kennzeile, Zahlkachel } from '../diagramme/Kachel'
import type { LinienPunkt, LinienReihe } from '../diagramme/Linie'
import { monatsKuerzel } from '../format'
import type { Groesse, Jahresgang, Wert, Zeitraum } from '../typen'
import { WertAnzahl, WertText, WertZahl, durchschnitt, zahlOderLuecke } from '../wert'

/** Unterzeile einer Lage: über mehrere Monate zählen nur Anlagen mit jedem Monat des Zeitraums. */
export function jeAnlage(zr: Zeitraum, was: string): string {
  return zr.art === 'monat' ? `${was}, Median der Anlagen` : `${was}, Median der Anlagen mit jedem Monat des Zeitraums`
}

/** «Gesamt»: kein Wert je Anlage — der Satz und der Weg zu «12 Monate». */
export function OhneWertJeAnlage({ zu12 }: { zu12: () => void }) {
  return (
    <div>
      <p className="big">Über die ganze Zeit zeigt die Seite keinen Wert je Anlage.</p>
      <button type="button" className="more linkknopf" onClick={zu12}>
        Einen Monat, «12 Monate» oder ein Jahr wählen — etwa «12 Monate» →
      </button>
    </div>
  )
}

interface KachelProps {
  titel: ReactNode
  /** Lage im Zeitraum (`null` bei «Gesamt»). */
  g: Groesse | null
  vorjahr?: boolean
  format: (x: number) => string
  einheit?: string
}

/** Kachel einer Lage: Median groß, im Fuß der Durchschnitt und die Anlagenzahl; bei «Gesamt» kein Wert. */
export function LageKachel({ titel, g, vorjahr = false, format, einheit }: KachelProps) {
  if (g === null) {
    return <Zahlkachel titel={titel} fuss="über die ganze Zeit kein Wert je Anlage"><span className="unter">—</span></Zahlkachel>
  }
  return <WertKachel titel={titel} w={vorjahr ? g.vorjahr : g.zeitraum} format={format} einheit={einheit} />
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
