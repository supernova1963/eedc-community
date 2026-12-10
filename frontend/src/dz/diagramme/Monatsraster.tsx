// Monatsraster (Ertrag gegen Soll): Zeile je Jahr, Feld je Monat, sieben Farbstufen um 100 % wie im Mockup. Ein Feld
// ohne Wert (unter der Mindestgruppe oder nicht in der Antwort) bleibt leer; der vorläufige Monat ist gekennzeichnet.
// Die Farben stehen als Variablen in dz.css (hell und dunkel), hier nur die Stufe als Klasse.
// Schmaler als das Raster (Telefonbreite): der Schiebebereich steht beim Öffnen am rechten Rand, damit die jüngsten
// Monate sichtbar sind; die Spalte mit dem Jahr bleibt beim Schieben stehen (dz.css, `.raster-rahmen`).
import { useLayoutEffect, useRef } from 'react'

import { monatsKuerzel, zahl } from '../format'
import type { MonatsWert } from '../typen'
import { useMindestgruppe, wertSatz, zahlOderLuecke } from '../wert'

/** Obere Grenzen der Stufen 0 … 5 in Prozent (Stufe 6 darüber); «bis 103» ist die Mitte um 100. */
const STUFEN: [number, boolean][] = [[85, false], [92, false], [97, false], [103, true], [110, true], [118, true]]

/** Farbstufe eines Werts: `true` heißt «bis einschließlich», sonst «unter». */
function stufe(x: number): number {
  const i = STUFEN.findIndex(([grenze, einschliesslich]) => (einschliesslich ? x <= grenze : x < grenze))
  return i === -1 ? STUFEN.length : i
}

interface Props {
  zellen: MonatsWert[]
  /** Jüngster Monat der Seite, wenn er «vorläufig» ist (Kopf der Antwort). */
  vorlaeufig: string | null
  beschreibung: string
}

export function Monatsraster({ zellen, vorlaeufig, beschreibung }: Props) {
  const m = useMindestgruppe()
  const jahre = Array.from(new Set(zellen.map((z) => z.monat.slice(0, 4))))
  const je = new Map(zellen.map((z) => [z.monat, z]))
  const prozent = (x: number) => `${zahl(x)} % des Solls`
  const rahmen = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const r = rahmen.current
    if (r) r.scrollLeft = r.scrollWidth
  }, [zellen.length])
  return (
    <div className="raster">
      <div className="raster-rahmen" ref={rahmen}>
        <div className="hm" style={{ gridTemplateColumns: '44px repeat(12, minmax(0, 1fr))' }} role="img" aria-label={beschreibung}>
          <div className="hl jahr" />
          {Array.from({ length: 12 }, (_, i) => <div className="hl kopf" key={i}>{monatsKuerzel(i + 1)}</div>)}
          {jahre.map((jahr) => (
            <Zeile key={jahr} jahr={jahr} je={je} vorlaeufig={vorlaeufig} satz={(z) => wertSatz(z, prozent, m)} />
          ))}
        </div>
      </div>
      <div className="ramp" aria-hidden="true">
        <span>unter Soll</span>
        <div>{Array.from({ length: 7 }, (_, i) => <i key={i} className={`s${i}`} />)}</div>
        <span>über Soll</span>
        <span className="ramp-mitte">100 = wie im langjährigen Mittel</span>
      </div>
    </div>
  )
}

function Zeile({ jahr, je, vorlaeufig, satz }: {
  jahr: string; je: Map<string, MonatsWert>; vorlaeufig: string | null; satz: (z: MonatsWert) => string
}) {
  return (
    <>
      <div className="hl jahr">{jahr}</div>
      {Array.from({ length: 12 }, (_, i) => {
        const monat = `${jahr}-${String(i + 1).padStart(2, '0')}`
        const z = je.get(monat)
        const x = zahlOderLuecke(z)
        const vorl = monat === vorlaeufig
        const titel = z ? `${monatsKuerzel(i + 1)} ${jahr}: ${satz(z)}${vorl ? ', vorläufig' : ''}` : undefined
        return (
          <div key={monat} className={`hc${x === null ? ' leer' : ` s${stufe(x)}`}${vorl ? ' vorlaeufig' : ''}`} title={titel}
            data-monat={monat}>
            {x === null ? null : zahl(x)}
          </div>
        )
      })}
    </>
  )
}
