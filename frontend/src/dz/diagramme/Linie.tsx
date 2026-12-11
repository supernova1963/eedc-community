// Linie (Recharts): Fadenkreuz und Werte-Anzeige am Zeiger und per Tastatur (Pfeiltasten, `accessibilityLayer`).
// Die Anzeige nennt je Reihe Wert, Einheit und Anlagenzahl; ein Punkt unter der Mindestgruppe ist eine Lücke in
// der Linie, die Anzeige sagt «keine Anlage» bzw. «weniger als 3 Anlagen» (`wert.tsx`). Ein Punkt, den die Antwort nicht
// trägt, fehlt ganz.
// Mit `band` zeichnet die Linie zu einer Reihe die mittlere Hälfte der Anlagen (Quartile aus der Antwort) als Fläche —
// nur, wo die Antwort Quartile trägt (ab `kopf.quartile_ab` Anlagen); gerechnet wird nichts.
// Schritt A6: Eine Reihe kann eine öffentliche Reihe sein (`{ oeffentlich: Zahl }`, etwa Sonnenschein in Prozent des
// Mittels) — die Anzeige nennt dann die Zahl ohne Anlagenzahl. Eine Reihe kann gestrichelt sein: sie verbindet ihre
// Punkte über Monate ohne Punkt hinweg (zwei Werte der Antwort, keine Zwischenwerte); ein Punkt, der nur die Linie
// anschließt (`nurLinie`), erscheint nicht in der Anzeige.
import { Area, CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { achse } from '../format'
import type { Wert } from '../typen'
import { WertText, lageWerte, zahlOderLuecke } from '../wert'

export interface LinienReihe {
  schluessel: string
  name: string
  /** Farbe aus den Variablen: `akt` (Akzent), `mute`, `c1` … `c4`. */
  farbe: 'akt' | 'mute' | 'c1' | 'c2' | 'c3' | 'c4'
  /** Gestrichelt, über fehlende Punkte hinweg verbunden. */
  gestrichelt?: boolean
}

/** Wert einer öffentlichen Reihe (keine Anlagenzahl, nie über die Antwortform). */
export interface OeffentlicherWert {
  oeffentlich: number
}

export type LinienWert = Wert | OeffentlicherWert

function istOeffentlich(w: LinienWert | undefined): w is OeffentlicherWert {
  return !!w && 'oeffentlich' in w
}

function zahlDerLinie(w: LinienWert | undefined): number | null {
  return istOeffentlich(w) ? w.oeffentlich : zahlOderLuecke(w)
}

export interface LinienPunkt {
  /** Beschriftung der Achse; eindeutig je Punkt. */
  x: string
  /** Überschrift der Werte-Anzeige. */
  titel: string
  werte: Record<string, LinienWert | undefined>
  /** Schlüssel, deren Wert hier nur die Linie anschließt (nicht in der Anzeige). */
  nurLinie?: string[]
}

interface Props {
  punkte: LinienPunkt[]
  reihen: LinienReihe[]
  /** Zahl mit Einheit für die Werte-Anzeige. */
  format: (x: number) => string
  /** Beschreibung für Vorlesegeräte. */
  beschreibung: string
  hoehe?: number
  /** Nur diese Beschriftungen der Achse zeigen (sonst alle). */
  ticks?: string[]
  tickFormat?: (x: string) => string
  /** Anlagenzahl in der Werte-Anzeige (aus, wenn der Wert selbst eine Anlagenzahl ist). */
  mitAnzahl?: boolean
  /** Schlüssel der Reihe, deren mittlere Hälfte (Quartile der Antwort) als Fläche erscheint. */
  band?: string
}

function Anzeige({ punkte, reihen, format, mitAnzahl, active, label }: Props & { active?: boolean; label?: string }) {
  if (!active || label === undefined) return null
  const punkt = punkte.find((p) => p.x === label)
  if (!punkt) return null
  const zeilen = reihen.filter((r) => r.schluessel in punkt.werte && punkt.werte[r.schluessel] !== undefined
    && !punkt.nurLinie?.includes(r.schluessel))
  if (!zeilen.length) return null
  return (
    <div className="tip">
      <div className="tip-t">{punkt.titel}</div>
      {zeilen.map((r) => {
        const w = punkt.werte[r.schluessel]
        return (
          <div className="tip-z" key={r.schluessel}>
            <i className={`key ${r.farbe === 'akt' ? '' : r.farbe}`} />
            <span className="tip-n">{r.name}</span>
            {istOeffentlich(w)
              ? <span className="wert"><span className="zahl">{format(w.oeffentlich)}</span></span>
              : <WertText w={w} format={format} mitAnzahl={mitAnzahl ?? true} />}
          </div>
        )
      })}
    </div>
  )
}

/** Ein Punkt ohne Nachbarn in der Linie (Lücken links und rechts) wäre ohne Marke unsichtbar. */
function einzeln(daten: Record<string, unknown>[], schluessel: string, i: number): boolean {
  const da = (j: number) => typeof daten[j]?.[schluessel] === 'number'
  return da(i) && !da(i - 1) && !da(i + 1)
}

const BAND = '__band'

export function Linie(props: Props) {
  const { punkte, reihen, beschreibung, hoehe = 210, ticks, tickFormat, band } = props
  const daten = punkte.map((p) => {
    const zeile: Record<string, string | number | null | [number, number]> = { x: p.x }
    for (const r of reihen) {
      if (p.werte[r.schluessel] !== undefined) zeile[r.schluessel] = zahlDerLinie(p.werte[r.schluessel])
    }
    if (band) {
      const b = p.werte[band]
      const l = istOeffentlich(b) ? null : lageWerte(b)
      zeile[BAND] = l && l.q1 !== undefined && l.q3 !== undefined ? [l.q1, l.q3] : null
    }
    return zeile
  })
  const Diagramm = band ? ComposedChart : LineChart
  const bandFarbe = reihen.find((r) => r.schluessel === band)?.farbe ?? 'akt'
  return (
    <div className="linie">
      <ResponsiveContainer width="100%" height={hoehe} initialDimension={{ width: 600, height: hoehe }}>
        <Diagramm
          data={daten}
          margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
          accessibilityLayer
          role="img"
          aria-label={beschreibung}
        >
          <CartesianGrid vertical={false} />
          <XAxis dataKey="x" ticks={ticks} tickFormatter={tickFormat} interval={ticks ? 0 : 'preserveStartEnd'} tickLine={false} />
          <YAxis width={44} tickFormatter={(v: number) => achse(v)} axisLine={false} tickLine={false} allowDecimals={false} />
          {band ? (
            <Area dataKey={BAND} type="linear" className={`band-${bandFarbe}`} stroke="none" isAnimationActive={false}
              connectNulls={false} activeDot={false} name="mittlere Hälfte" />
          ) : null}
          <Tooltip
            cursor={{ className: 'fadenkreuz' }}
            isAnimationActive={false}
            content={({ active, label }) => <Anzeige {...props} active={active} label={label as string | undefined} />}
          />
          {reihen.map((r) => (
            <Line
              key={r.schluessel}
              type="linear"
              dataKey={r.schluessel}
              name={r.name}
              className={`ln-${r.farbe}${r.gestrichelt ? ' ln-strich' : ''}`}
              dot={(d: { cx?: number; cy?: number; index?: number }) => einzeln(daten, r.schluessel, d.index ?? -1) && d.cx !== undefined && d.cy !== undefined
                ? <circle key={`${r.schluessel}-${d.index}`} cx={d.cx} cy={d.cy} r={3} className={`pkt-${r.farbe}`} />
                : <g key={`${r.schluessel}-${d.index}`} />}
              activeDot={{ r: 4, className: `pkt-${r.farbe}` }}
              connectNulls={!!r.gestrichelt}
              isAnimationActive={false}
            />
          ))}
        </Diagramm>
      </ResponsiveContainer>
    </div>
  )
}
