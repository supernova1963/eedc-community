// Seite «Anlage wie meine» (Schritt A5): Flächen nach der Antwort der Route `rechner` (backend/api/dz_rechner.py), Aufbau
// nach dem Mockup. Links die Merkmale als Knopfreihen (Werte und Namen aus `filter.optionen`), rechts die Vergleichsgruppe
// und was diese Anlagen leisten, darunter die zwei Jahresgänge. Die Gruppe, ihre Erweiterung und jede Zahl bildet der
// Server; die Seite zeigt, formatiert und zeichnet Marken auf feste Skalen. Keine Differenz zweier Gruppen, keine
// Hochrechnung auf eine gedachte Anlagengröße, kein Wert einer einzelnen Anlage. Texte sind Entwürfe (Bau-Konzept §2 Regel 10).
//
// «Gruppe merken»: die Merkmale der jetzigen Auswahl stehen als ein Parameter `m` in der Adresse (ohne Zeitraum); solange
// er steht, ruft die Seite die Route ein zweites Mal mit diesen Merkmalen und dem aktuellen Zeitraum.
import { useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'

import { useRoute } from '../api'
import { Linie, type LinienPunkt, type LinienReihe } from '../diagramme/Linie'
import { Skala } from '../diagramme/Skala'
import { anlagen, anlagenWort, mitEinheit, monatsKuerzel, monatsname, prozent, zahl } from '../format'
import { regionsname } from '../regionen'
import { Filterzeile } from '../teile/Filterzeile'
import { Flaeche } from '../teile/Flaeche'
import { Seitenrahmen } from '../teile/Seitenrahmen'
import { zeitraumText } from '../teile/Zeitraum'
import type { MonatsWert, RechnerAntwort, RechnerMerkmal, Wert, Zeitraum } from '../typen'
import { EIGENE_FILTER, useFilter, type Filter, type FilterWechsel } from '../useFilter'
import {
  EINZELNE_ANLAGE, GENUG_ANLAGEN, WertAnzahl, abAnlagen, WertN, WertZahl, durchschnitt, grauSatz, nichtWaehlbarSatz, ohneAnlage,
  restfallZahl, useMindestgruppe, wenigerAls, zahlOderLuecke,
} from '../wert'

/** Feste, runde Grenzen der Skalen je Kennzahl (Mockup); kein Wert der Antwort dient als Rand. Mengen im Zeitraum haben
 *  eine Spanne für einen Monat und eine für mehrere Monate. Der Ertrag je kWp eines Monats hat drei Stufen nach der
 *  Jahreszeit (Gernot 11.12.2026). */
export const SKALA = {
  jahresertrag: [500, 1300],
  ertrag_winter: [0, 75],
  ertrag_uebergang: [0, 150],
  ertrag_sommer: [0, 200],
  ertrag_mehrere: [0, 1300],
  prozent: [0, 100],
  wirkungsgrad: [50, 100],
  kapazitaet: [0, 30],
  arbeitszahl: [1, 6],
  wp_strom_monat: [0, 1500],
  wp_strom_mehrere: [0, 8000],
  wallbox_monat: [0, 600],
  wallbox_mehrere: [0, 6000],
  verbrauch: [10, 30],
} as const satisfies Record<string, readonly [number, number]>

/** Skala der Zeile «Ertrag je kWp …» nach dem Zeitraum (Gernot 11.12.2026): ein Monat nach seinem Kalendermonat —
 *  November bis Februar 0 bis 75, März, September und Oktober 0 bis 150, April bis August 0 bis 200 kWh/kWp; zwölf Monate
 *  («12 Monate» oder ein volles Jahr) die Skala des Jahresertrags; weniger Monate 0 bis 1 300. */
export function ertragSkala(zr: Zeitraum): readonly [number, number] {
  if (zr.art === 'monat' && zr.von) {
    const monat = Number(zr.von.slice(5, 7))
    if (monat >= 11 || monat <= 2) return SKALA.ertrag_winter
    return monat >= 4 && monat <= 8 ? SKALA.ertrag_sommer : SKALA.ertrag_uebergang
  }
  return zr.monate === 12 ? SKALA.jahresertrag : SKALA.ertrag_mehrere
}

/** Die gemerkte Gruppe aus der Adresse (`m`) als Filter mit dem aktuellen Zeitraum. */
function gemerkterFilter(filter: Filter): Filter | null {
  if (!filter.m) return null
  const m = new URLSearchParams(filter.m)
  const wert = (k: RechnerMerkmal) => m.get(k) || null
  return { ...filter, g: wert('g'), r: wert('r'), a: wert('a'), sp: wert('sp'), wp: wert('wp'), ea: wert('ea'), m: null }
}

/** Die Merkmale der jetzigen Auswahl als Wert von `m` (Größe immer mit ihrem Schlüssel, «egal» fehlt). */
function merkwert(a: RechnerAntwort): string {
  const s = new URLSearchParams()
  for (const e of a.gruppe.merkmale) if (e.gewaehlt) s.set(e.merkmal, e.gewaehlt.schluessel)
  return s.toString()
}

/** Satz der Gruppe aus der Antwort: Größenklasse (gegebenenfalls verbreitert) und die berücksichtigten Merkmale. */
export function satzDerGruppe(g: RechnerAntwort['gruppe']): string {
  const teile = [g.groessenklasse.name]
  for (const e of g.merkmale.slice(1)) {
    if (e.gewaehlt && !e.weggelassen) teile.push(e.gewaehlt.satz ?? regionsname(e.gewaehlt.schluessel))
  }
  return teile.join(' · ')
}

/** Restfall: die Antwort hat Merkmale weggelassen oder die Größenklasse verbreitert (alter Link, Wechsel des Zeitraums). */
function istRestfall(a: RechnerAntwort): boolean {
  return a.gruppe.weggelassen.length > 0 || a.gruppe.groessenklasse.verbreitert
}

/** Wann eine Anlage «mit Daten» zählt: im Monat bzw. in jedem Monat des Zeitraums. */
function wannMitDaten(zr: Zeitraum): string {
  return zr.art === 'monat' || !zr.von || !zr.bis
    ? zeitraumText(zr) : `in jedem Monat, ${monatsname(zr.von)} bis ${monatsname(zr.bis)}`
}

/** Hinweis zur Gruppe: eine einzelne Anlage mit Daten (Schritt A5b; die Zahl kommt aus der Antwort, `gruppe.mit_daten`
 *  bzw. bei «Gesamt» `gruppe.anlagen`) oder genug Anlagen; im Restfall, für welche Gruppe die Werte unten gelten. Die
 *  Sätze, die die Mindestgruppe nennen, stehen in `wert.tsx`. */
function Hinweis({ a }: { a: RechnerAntwort }) {
  const g = a.gruppe
  if (!istRestfall(a)) {
    const zaehlend = g.mit_daten ?? g.anlagen
    const einzeln = zaehlend.status !== 'unter_mindestgruppe' && zaehlend.n === 1
    return <p className="fn">{einzeln ? EINZELNE_ANLAGE : GENUG_ANLAGEN}</p>
  }
  const weg = g.weggelassen.map((w) => w.name)
  return (
    <p className="fn hinweis-erweitert" role="note">
      Die Werte unten gelten für: <b>{satzDerGruppe(g)}</b>
      {weg.length ? <> (ohne {weg.join(', ')})</> : null}
      {' — '}<WertZahl w={g.anlagen} format={(x) => anlagen(x)} />
      {g.mit_daten !== null
        ? <>, davon <WertZahl w={g.mit_daten} format={(x) => zahl(x)} /> mit Daten {wannMitDaten(a.filter.zeitraum)}</>
        : null}
      .
    </p>
  )
}

function MitDaten({ a }: { a: RechnerAntwort }) {
  const w = a.gruppe.mit_daten
  if (w === null) return <p className="fn">Über die ganze Zeit zählt jede Anlage der Gruppe.</p>
  return <p className="fn mit-daten">davon <WertZahl w={w} format={(x) => zahl(x)} /> mit Daten {wannMitDaten(a.filter.zeitraum)}</p>
}

function Merkmale({ a, filter, setze }: { a: RechnerAntwort; filter: Filter; setze: (w: FilterWechsel) => void }) {
  const m = useMindestgruppe()
  const g = a.gruppe
  const gesamt = a.filter.zeitraum.art === 'gesamt'
  return (
    <Flaeche klasse="p w1 merkmale" titel="Merkmale" unter="Jede Auswahl verengt die Vergleichsgruppe">
      {a.filter.optionen.merkmale.map((mk) => {
        const eintrag = g.merkmale.find((e) => e.merkmal === mk.merkmal)
        const gewaehlt = mk.merkmal === 'g' ? (filter.g ?? a.filter.optionen.groesse_vorgabe) : filter[mk.merkmal]
        const weg = !!eintrag?.weggelassen
        const verbreitert = mk.merkmal === 'g' && g.groessenklasse.verbreitert
        const knoepfe = [
          ...(mk.merkmal === 'g' ? [] : [{ schluessel: null as string | null, name: 'egal', waehlbar: true }]),
          ...mk.werte.map((w) => ({
            schluessel: w.schluessel as string | null, name: w.name ?? regionsname(w.schluessel), waehlbar: w.waehlbar,
          })),
        ]
        return (
          <div className={`fld${weg ? ' weg' : ''}`} key={mk.merkmal} data-merkmal={mk.merkmal}>
            <span>
              {mk.name}{mk.merkmal === 'g' ? ' in kWp' : ''}
              {weg ? <em className="weg-satz"> · für diese Gruppe nicht berücksichtigt</em> : null}
              {verbreitert ? <em className="weg-satz"> · verbreitert auf {g.groessenklasse.name}</em> : null}
            </span>
            <div className="seg" role="group" aria-label={mk.name}>
              {knoepfe.map((k) => {
                const an = (k.schluessel ?? null) === (gewaehlt ?? null)
                const name = mk.merkmal === 'g' ? k.name.replace(' kWp', '') : k.name
                // Grau und nicht klickbar, wozu es keine Anlage mit Daten gibt; der gewählte Wert und «egal» nie.
                const grau = !k.waehlbar && !an
                const satz = grau ? nichtWaehlbarSatz(m, gesamt) : undefined
                return (
                  <button key={k.schluessel ?? 'egal'} type="button" className={an ? 'on' : grau ? 'grau' : undefined}
                    aria-pressed={an} disabled={grau} title={satz} aria-label={satz ? `${name}: ${satz}` : undefined}
                    onClick={() => setze({ [mk.merkmal]: k.schluessel } as FilterWechsel)}>
                    {name}
                  </button>
                )
              })}
            </div>
          </div>
        )
      })}
      <p className="fn">
        Die Größenklassen folgen den Grenzen bei 2, 7, 10, 15, 25, 30 und 40 kWp. {grauSatz(m, gesamt)}
      </p>
    </Flaeche>
  )
}

function Vergleichsgruppe({ a, gemerkt, merken, loesen }: {
  a: RechnerAntwort; gemerkt: boolean; merken: () => void; loesen: () => void
}) {
  const zr = a.filter.zeitraum
  return (
    <Flaeche titel="Vergleichsgruppe" unter={satzDerGruppe(a.gruppe)}>
      <div className="vg">
        {istRestfall(a) ? (
          <div className="restfall">
            <div className="hero"><span className="zahl">{restfallZahl(a.kopf.mindestgruppe)}</span></div>
            <p className="fn">
              Anlagen mit genau diesen Merkmalen{zr.art === 'gesamt' ? '' : ` und Daten ${wannMitDaten(zr)}`}
            </p>
          </div>
        ) : (
          <div>
            <div className="hero"><WertZahl w={a.gruppe.anlagen} format={(x) => <>{zahl(x)}<small>{anlagenWort(x)}</small></>} /></div>
            <MitDaten a={a} />
          </div>
        )}
        <Hinweis a={a} />
      </div>
      <div className="vg-merken">
        <div className="btns">
          <button className="btn pri" type="button" onClick={merken}>
            {gemerkt ? 'Diese Gruppe stattdessen merken' : 'Gruppe merken und vergleichen'}
          </button>
          {gemerkt ? <button className="btn" type="button" onClick={loesen}>Vergleich lösen</button> : null}
        </div>
        <p className="fn">
          {gemerkt
            ? 'Ändere ein Merkmal: Die grauen Marken zeigen die gemerkte Gruppe.'
            : 'Merke dir diese Gruppe und ändere dann ein Merkmal, zum Beispiel den Speicher.'}
        </p>
      </div>
    </Flaeche>
  )
}

interface Zeile {
  schluessel: string
  name: string
  unter: ReactNode
  w: Wert | null
  /** Wert der gemerkten Gruppe; `undefined`: kein Vergleich, `null`: die gemerkte Gruppe trägt die Zeile nicht. */
  gemerkt?: Wert | null
  skala: readonly [number, number]
  stellen: number
  einheit: string
  /** Satz, wenn der Zeitraum die Zeile nicht trägt (`w === null`). */
  ohne?: string
  /** Seite des Bauteils. */
  seite?: string
  /** Anteil (Wert in Prozent über `von` Anlagen): unten «n von m Anlagen» statt Durchschnitt. */
  anteil?: boolean
}

function ErgebnisZeile({ z, suche }: { z: Zeile; suche: string }) {
  const m = useMindestgruppe()
  const kurz = (x: number) => zahl(x, z.stellen)
  const lang = (x: number) => mitEinheit(x, z.einheit, z.stellen)
  const d = durchschnitt(z.w)
  const von = z.w && z.w.status !== 'unter_mindestgruppe' ? z.w.von : undefined
  return (
    <div className="erg" data-zeile={z.schluessel}>
      <div>
        <div className="erg-name">{z.seite ? <Link to={{ pathname: z.seite, search: suche }}>{z.name}</Link> : z.name}</div>
        <div className="fn">{z.unter}</div>
      </div>
      <div>
        {z.w === null ? <p className="fn">{z.ohne}</p> : (
          <Skala w={z.w} gemerkt={z.gemerkt} unten={z.skala[0]} oben={z.skala[1]}
            format={lang} achse={(x) => mitEinheit(x, z.einheit, 0)} beschreibung={z.name} />
        )}
      </div>
      <div className="erg-wert">
        {z.w === null ? <span className="unter">—</span> : (
          <div className="gr"><WertZahl w={z.w} format={(x) => <>{kurz(x)}{z.einheit ? <small>{z.einheit}</small> : null}</>} /></div>
        )}
        <div className="fn">
          {z.anteil && von !== undefined && zahlOderLuecke(z.w) !== null
            ? <><WertN w={z.w} /> von {anlagen(von)}</>
            : zahlOderLuecke(d) !== null ? <>Durchschnitt <WertZahl w={d} format={kurz} /> · <WertAnzahl w={z.w} /></> : null}
        </div>
        {z.gemerkt !== undefined ? (
          <div className="fn gemerkt">
            {zahlOderLuecke(z.gemerkt) !== null
              ? <>gemerkt <WertZahl w={z.gemerkt} format={kurz} /></>
              : z.gemerkt === null ? 'in der gemerkten Gruppe ohne Wert' : `in der gemerkten Gruppe ${wenigerAls(m)}`}
          </div>
        ) : null}
      </div>
    </div>
  )
}

function zeilen(a: RechnerAntwort, b: RechnerAntwort | null): Zeile[] {
  const zr = a.filter.zeitraum
  const l = a.leistung
  const lb = b?.leistung
  const monat = zr.art === 'monat'
  const ohneMehr = zr.art === 'gesamt' ? 'über die ganze Zeit kein Wert je Anlage' : 'nur für einen einzelnen Monat'
  const gm = <T,>(f: (x: NonNullable<typeof lb>) => T): T | undefined => (lb === undefined ? undefined : f(lb))
  const immer: Zeile[] = [
    { schluessel: 'jahresertrag', name: 'Jahresertrag je kWp',
      unter: <>kWh je kWp und Jahr; davon hochgerechnet: <WertZahl w={l.jahresertrag.davon_hochgerechnet} format={(x) => anlagen(x)} /></>,
      w: l.jahresertrag.lage, gemerkt: gm((x) => x.jahresertrag.lage), skala: SKALA.jahresertrag, stellen: 0, einheit: 'kWh/kWp' },
    { schluessel: 'ertrag', name: `Ertrag je kWp ${zeitraumText(zr)}`,
      unter: monat ? 'kWh je kWp im Monat' : 'kWh je kWp, Anlagen mit jedem Monat des Zeitraums',
      w: l.ertrag_je_kwp, gemerkt: gm((x) => x.ertrag_je_kwp), skala: ertragSkala(zr),
      stellen: monat ? 1 : 0, einheit: 'kWh/kWp', ohne: 'über die ganze Zeit kein Wert je Anlage' },
    { schluessel: 'autarkie', name: 'Autarkie', unter: 'Anteil des Verbrauchs aus eigener Erzeugung',
      w: l.autarkie_prozent, gemerkt: gm((x) => x.autarkie_prozent), skala: SKALA.prozent, stellen: 1, einheit: '%', ohne: ohneMehr },
    { schluessel: 'eigenverbrauch', name: 'Eigenverbrauch', unter: 'Anteil der Erzeugung, der im Haus bleibt',
      w: l.eigenverbrauch_prozent, gemerkt: gm((x) => x.eigenverbrauch_prozent), skala: SKALA.prozent, stellen: 1,
      einheit: '%', ohne: ohneMehr },
  ]
  const bauteile: Zeile[] = []
  if (l.speicher) {
    const s = l.speicher
    // Die Anteil-Zeile eines gewählten Merkmals steht nicht in der Antwort (Gernot 11.12.2026: «Zeile weglassen»); was
    // die jetzige Antwort nicht trägt, entfällt auch für die gemerkte Gruppe.
    if (s.anteil) {
      bauteile.push({ schluessel: 'speicher-anteil', name: 'Anlagen mit Speicher', unter: 'Anteil der Gruppe', w: s.anteil,
        gemerkt: gm((x) => x.speicher?.anteil ?? null), skala: SKALA.prozent, stellen: 1, einheit: '%', seite: '/speicher', anteil: true })
    }
    bauteile.push(
      { schluessel: 'speicher-kapazitaet', name: 'Kapazität des Speichers', unter: 'kWh, Anlagen mit Speicher', w: s.kapazitaet_kwh,
        gemerkt: gm((x) => x.speicher?.kapazitaet_kwh ?? null), skala: SKALA.kapazitaet, stellen: 1, einheit: 'kWh', seite: '/speicher' },
      { schluessel: 'speicher-wirkungsgrad', name: 'Wirkungsgrad des Speichers', unter: 'Entladen geteilt durch geladen',
        w: s.wirkungsgrad, gemerkt: gm((x) => x.speicher?.wirkungsgrad ?? null), skala: SKALA.wirkungsgrad, stellen: 1,
        einheit: '%', seite: '/speicher' },
    )
  }
  if (l.waermepumpe) {
    const w = l.waermepumpe
    if (w.anteil) {
      bauteile.push({ schluessel: 'wp-anteil', name: 'Anlagen mit Wärmepumpe', unter: 'Anteil der Gruppe', w: w.anteil,
        gemerkt: gm((x) => x.waermepumpe?.anteil ?? null), skala: SKALA.prozent, stellen: 1, einheit: '%', seite: '/waermepumpe', anteil: true })
    }
    bauteile.push(
      { schluessel: 'wp-arbeitszahl', name: 'Arbeitszahl der Wärmepumpe', unter: 'Wärme je kWh Strom, je Anlage', w: w.arbeitszahl,
        gemerkt: gm((x) => x.waermepumpe?.arbeitszahl ?? null), skala: SKALA.arbeitszahl, stellen: 2, einheit: '', seite: '/waermepumpe' },
      { schluessel: 'wp-strom', name: 'Strom der Wärmepumpe', unter: `kWh ${zeitraumText(zr)}`, w: w.strom_kwh,
        gemerkt: gm((x) => x.waermepumpe?.strom_kwh ?? null), skala: monat ? SKALA.wp_strom_monat : SKALA.wp_strom_mehrere,
        stellen: 0, einheit: 'kWh', seite: '/waermepumpe' },
    )
  }
  if (l.emobilitaet) {
    const e = l.emobilitaet
    if (e.anteil_eauto) {
      bauteile.push({ schluessel: 'eauto-anteil', name: 'Anlagen mit E-Auto', unter: 'Anteil der Gruppe', w: e.anteil_eauto,
        gemerkt: gm((x) => x.emobilitaet?.anteil_eauto ?? null), skala: SKALA.prozent, stellen: 1, einheit: '%', seite: '/e-mobilitaet', anteil: true })
    }
    bauteile.push(
      { schluessel: 'wallbox-anteil', name: 'Anlagen mit Wallbox', unter: 'Anteil der Gruppe', w: e.anteil_wallbox,
        gemerkt: gm((x) => x.emobilitaet?.anteil_wallbox ?? null), skala: SKALA.prozent, stellen: 1, einheit: '%', seite: '/e-mobilitaet', anteil: true },
      { schluessel: 'wallbox-ladung', name: 'Ladung an der Wallbox', unter: `kWh ${zeitraumText(zr)}`, w: e.ladung_wallbox_kwh,
        gemerkt: gm((x) => x.emobilitaet?.ladung_wallbox_kwh ?? null), skala: monat ? SKALA.wallbox_monat : SKALA.wallbox_mehrere,
        stellen: 0, einheit: 'kWh', seite: '/e-mobilitaet' },
      { schluessel: 'wallbox-sonne', name: 'Sonnenanteil beim Laden', unter: 'Anteil der Wallbox-Ladung aus PV', w: e.pv_anteil_wallbox,
        gemerkt: gm((x) => x.emobilitaet?.pv_anteil_wallbox ?? null), skala: SKALA.prozent, stellen: 1, einheit: '%', seite: '/e-mobilitaet' },
      { schluessel: 'eauto-verbrauch', name: 'Verbrauch des E-Autos', unter: 'kWh je 100 km, mit Ladeverlusten', w: e.verbrauch_je_100km,
        gemerkt: gm((x) => x.emobilitaet?.verbrauch_je_100km ?? null), skala: SKALA.verbrauch, stellen: 1, einheit: 'kWh', seite: '/e-mobilitaet' },
    )
  }
  // Zeilen der Bauteile erscheinen nur mit Wert.
  return [...immer, ...bauteile.filter((z) => zahlOderLuecke(z.w) !== null)]
}

function Leistung({ a, b, bFehler }: { a: RechnerAntwort; b: RechnerAntwort | null; bFehler: string | null }) {
  const { search } = useLocation()
  const m = useMindestgruppe()
  return (
    <Flaeche titel="Was diese Anlagen leisten"
      unter={`Median der Vergleichsgruppe; das Band zeigt die mittlere Hälfte der Anlagen (ab ${a.kopf.quartile_ab} Anlagen)`}>
      <div className="leg">
        <span><i className="key md-key" />Median</span>
        <span><i className="sw band akt" />mittlere Hälfte der Anlagen</span>
        {b ? <span><i className="key mute" />gemerkte Gruppe</span> : null}
      </div>
      {b ? (
        <p className="gemerkt-satz">
          Gemerkt: <b>{satzDerGruppe(b.gruppe)}</b> · <WertZahl w={b.gruppe.anlagen} format={(x) => anlagen(x)} />
          {b.gruppe.weggelassen.length ? <> · nicht berücksichtigt: {b.gruppe.weggelassen.map((w) => w.name).join(', ')}</> : null}
        </p>
      ) : null}
      {bFehler ? <p className="note fehler">{bFehler}</p> : null}
      <div>
        {zeilen(a, b).map((z) => <ErgebnisZeile key={z.schluessel} z={z} suche={search} />)}
      </div>
      <p className="fn">
        Zeilen zu Speicher, Wärmepumpe und E-Auto erscheinen nur mit Wert{m !== null ? ` (${abAnlagen(m)} der Gruppe)` : ''}; jede
        führt zu ihrer Seite. Die eigene Anlage zeigt eedc in der App.
      </p>
    </Flaeche>
  )
}

function jahresgangPunkte(a: RechnerAntwort, b: RechnerAntwort | null, reihe: 'ertrag_je_kwp' | 'autarkie_prozent'): LinienPunkt[] {
  const jg = a.jahresgang!
  const nr = (e: MonatsWert) => Number(e.monat.slice(5, 7))
  return Array.from({ length: 12 }, (_, i) => ({
    x: monatsKuerzel(i + 1),
    titel: `${monatsKuerzel(i + 1)} ${jg.jahr}`,
    werte: {
      akt: jg[reihe].find((e) => nr(e) === i + 1),
      ...(b?.jahresgang ? { gem: b.jahresgang[reihe].find((e) => nr(e) === i + 1) } : {}),
    },
  }))
}

function Jahresgaenge({ a, b }: { a: RechnerAntwort; b: RechnerAntwort | null }) {
  const m = useMindestgruppe()
  const jg = a.jahresgang
  if (!jg) return null
  const reihen: LinienReihe[] = [
    { schluessel: 'akt', name: 'Vergleichsgruppe', farbe: 'akt' },
    ...(b?.jahresgang ? [{ schluessel: 'gem', name: 'gemerkte Gruppe', farbe: 'mute' as const }] : []),
  ]
  const legende = (
    <div className="leg">
      <span><i className="key" />Median der Vergleichsgruppe</span>
      <span><i className="sw band akt" />mittlere Hälfte</span>
      {b?.jahresgang ? <span><i className="key mute" />gemerkte Gruppe</span> : null}
    </div>
  )
  return (
    <div className="g g2">
      <Flaeche titel="Ertrag je kWp je Monat" unter={`Median der Vergleichsgruppe ${jg.jahr}, kWh je kWp`}>
        {legende}
        <Linie punkte={jahresgangPunkte(a, b, 'ertrag_je_kwp')} reihen={reihen} band="akt" format={(x) => mitEinheit(x, 'kWh/kWp', 1)}
          beschreibung={`Ertrag je kWp je Monat ${jg.jahr}`} />
        <p className="fn">Ein Monat {ohneAnlage(m)} bleibt eine Lücke in der Linie.</p>
      </Flaeche>
      <Flaeche titel="Autarkie je Monat" unter={`Median der Vergleichsgruppe ${jg.jahr}, gesendete Autarkie in Prozent`}>
        {legende}
        <Linie punkte={jahresgangPunkte(a, b, 'autarkie_prozent')} reihen={reihen} band="akt" format={(x) => prozent(x, 1)}
          beschreibung={`Autarkie je Monat ${jg.jahr}`} />
        <p className="fn">Die Autarkie ist der Wert, den eedc je Monat sendet; der Server rechnet sie nicht nach.</p>
      </Flaeche>
    </div>
  )
}

function Inhalt({ a, b, bFehler, filter, setze }: {
  a: RechnerAntwort; b: RechnerAntwort | null; bFehler: string | null; filter: Filter; setze: (w: FilterWechsel) => void
}) {
  return (
    <>
      <div className="row rechner">
        <Merkmale a={a} filter={filter} setze={setze} />
        <div className="w2 rechner-rechts">
          <Vergleichsgruppe a={a} gemerkt={filter.m !== null} merken={() => setze({ m: merkwert(a) })} loesen={() => setze({ m: null })} />
          <Leistung a={a} b={b} bFehler={bFehler} />
        </div>
      </div>
      <Jahresgaenge a={a} b={b} />
    </>
  )
}

export function Rechner() {
  const { filter, setze, zuruecksetzen, anlageInAdresse } = useFilter()
  const [versuch, setVersuch] = useState(0)
  const zustand = useRoute<RechnerAntwort>('rechner', filter, EIGENE_FILTER.rechner, versuch)
  const gf = gemerkterFilter(filter)
  const gemerkt = useRoute<RechnerAntwort>('rechner', gf ?? filter, EIGENE_FILTER.rechner, versuch, gf !== null)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  const b = gf !== null && (gemerkt.art === 'antwort' || gemerkt.art === 'laedt') ? gemerkt.daten : null
  const bFehler = gf !== null && (gemerkt.art === 'unbekannter_filter' || gemerkt.art === 'fehler')
    ? `Die gemerkte Gruppe ist nicht abrufbar: ${gemerkt.satz}` : null
  return (
    <Seitenrahmen
      titel="Anlage wie meine"
      gruppe={null}
      gruppenname={null}
      lead="Wähle, was du hast oder planst. Die Seite zeigt, was Anlagen mit denselben Merkmalen leisten. Merke dir eine Gruppe und ändere dann ein Merkmal: So stehen beide Gruppen nebeneinander, etwa mit und ohne Wärmepumpe."
      filterzeile={<Filterzeile antwort={a} filter={filter} setze={setze} eigene={['z']} />}
      zustand={zustand}
      anlageInAdresse={anlageInAdresse}
      zuruecksetzen={() => zuruecksetzen([...EIGENE_FILTER.rechner, 'm'])}
      nochmal={() => setVersuch((v) => v + 1)}
    >
      {(antwort) => <Inhalt a={antwort} b={b} bFehler={bFehler} filter={filter} setze={setze} />}
    </Seitenrahmen>
  )
}

