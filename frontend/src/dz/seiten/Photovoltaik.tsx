// Seite «Photovoltaik»: Flächen nach der Antwort der Route `photovoltaik` (backend/api/dz_photovoltaik.py), Aufbau nach
// dem Mockup. Die Seite zeigt, formatiert, setzt Balken und ordnet Zeilen nach dem Wert; sie bildet keine Summe, keine
// Quote, keine Klasse und keinen «besten Monat» — das alles steht in der Antwort. Keine größte und keine kleinste
// Anlage (§2 Regel 6). Texte sind Entwürfe (Bau-Konzept §2 Regel 10).
import { useState } from 'react'

import { useRoute } from '../api'
import { Rangbalken, type RangZeile } from '../diagramme/Balken'
import { Kennzeile, Zahlkachel } from '../diagramme/Kachel'
import { Monatsraster } from '../diagramme/Monatsraster'
import { Saeulen } from '../diagramme/Saeulen'
import { anlagen, anlagenWort, mitEinheit, monatAllein, monatsname, zahl } from '../format'
import { regionsname, reihenname } from '../regionen'
import { Filterzeile } from '../teile/Filterzeile'
import { Flaeche } from '../teile/Flaeche'
import { Quellenzeile, reiheSatz } from '../teile/Reihe'
import { Seitenrahmen } from '../teile/Seitenrahmen'
import type { MonatsWert, PhotovoltaikAntwort, Wert } from '../typen'
import { EIGENE_FILTER, useFilter } from '../useFilter'
import { WertAnzahl, WertText, WertZahl, durchschnitt, ohneAnlage, useMindestgruppe, wenigerAls, zahlOderLuecke } from '../wert'

const AUSRICHTUNG: Record<string, string> = {
  'süd': 'Süd', 'süd-ost': 'Süd-Ost', 'süd-west': 'Süd-West', ost: 'Ost', west: 'West', nord: 'Nord', 'nord-ost': 'Nord-Ost',
  'nord-west': 'Nord-West', 'ost-west': 'Ost-West', gemischt: 'Gemischt', unbekannt: 'Unbekannt',
}

const ausrichtungName = (a: string | undefined) => (a ? AUSRICHTUNG[a] ?? a : '')
const jahresertrag = (x: number) => mitEinheit(x, 'kWh/kWp')

/** Durchschnitt als kleine Zeile im Fuß einer Kachel. */
function Durchschnitt({ w, format }: { w: Wert; format: (x: number) => string }) {
  const d = durchschnitt(w)
  if (zahlOderLuecke(d) === null) return null
  return <>Durchschnitt <WertZahl w={d} format={format} /> · </>
}

function MonatKachel({ titel, w, format }: { titel: string; w: MonatsWert | null; format: (x: number) => string }) {
  const m = useMindestgruppe()
  return (
    <Zahlkachel titel={titel} fuss={w && zahlOderLuecke(w) !== null ? <>{monatAllein(w.monat)}, <WertAnzahl w={w} /></> : undefined}>
      {w ? <WertZahl w={w} format={(x) => <>{format(x)}<small>kWh/kWp</small></>} /> : <span className="unter">{wenigerAls(m)}</span>}
    </Zahlkachel>
  )
}

function Kennzahlen({ a }: { a: PhotovoltaikAntwort }) {
  const k = a.kennzahlen
  const jahr = a.ertrag_gegen_soll.jahr
  const je = k.jahresertrag
  const h = k.haeufigste_ausrichtung
  return (
    <div className="g g6">
      <Zahlkachel titel="Jahresertrag, Median" fuss={<><Durchschnitt w={je.lage} format={(x) => zahl(x)} /><WertAnzahl w={je.lage} /></>}>
        <WertZahl w={je.lage} format={(x) => <>{zahl(x)}<small>kWh/kWp</small></>} />
      </Zahlkachel>
      <Zahlkachel titel="Davon hochgerechnet" fuss="weniger als zwölf Monate, über das Soll aufs Jahr gerechnet">
        <WertZahl w={je.davon_hochgerechnet} format={(x) => <>{zahl(x)}<small>{anlagenWort(x)}</small></>} />
      </Zahlkachel>
      <Zahlkachel titel="Anlagengröße, Median" fuss={<><Durchschnitt w={k.kwp} format={(x) => zahl(x, 1)} /><WertAnzahl w={k.kwp} /></>}>
        <WertZahl w={k.kwp} format={(x) => <>{zahl(x, 1)}<small>kWp</small></>} />
      </Zahlkachel>
      <Zahlkachel titel="Typische Neigung"
        fuss={<>häufigste Ausrichtung <WertText w={h} format={() => ausrichtungName('ausrichtung' in h ? h.ausrichtung : undefined)} /></>}>
        <WertZahl w={k.neigung_grad} format={(x) => <>{zahl(x)}<small>Grad</small></>} />
      </Zahlkachel>
      <MonatKachel titel={`Bester Monat ${jahr ?? ''}`} w={k.bester_monat} format={(x) => zahl(x, 1)} />
      <MonatKachel titel={`Schwächster Monat ${jahr ?? ''}`} w={k.schwaechster_monat} format={(x) => zahl(x, 1)} />
    </div>
  )
}

function Verteilung({ a }: { a: PhotovoltaikAntwort }) {
  const median = zahlOderLuecke(a.kennzahlen.jahresertrag.lage)
  return (
    <Flaeche klasse="p w2" titel="Verteilung des Jahresertrags" unter="Zahl der Anlagen je Klasse, kWh je kWp und Jahr">
      <Saeulen
        saeulen={a.verteilung_jahresertrag.klassen.map((k) => ({ schluessel: k.klasse, name: k.name.replace(' kWh/kWp', ''), w: k }))}
        format={(x) => anlagen(x)}
        anzahl
        beschreibung="Verteilung des Jahresertrags je kWp"
      />
      <p className="fn">
        {median !== null ? `Die Hälfte der Anlagen liegt über ${zahl(median)} kWh je kWp. ` : ''}
        Anlagen mit weniger als zwölf Monaten sind über das langjährige Soll ihres Standorts auf ein Jahr hochgerechnet.
        Die Säulen folgen dem Filter und zeigen alle Klassen von 500 bis 1 300 kWh je kWp; eine Klasse {ohneAnlage(a.kopf.mindestgruppe)} bleibt leer.
      </p>
    </Flaeche>
  )
}

function NachAusrichtung({ a }: { a: PhotovoltaikAntwort }) {
  const nachWert = (x: Wert) => zahlOderLuecke(x) ?? -1
  const zeilen: RangZeile[] = a.nach_ausrichtung
    .filter((z) => zahlOderLuecke(z) !== null)
    .sort((x, y) => nachWert(y) - nachWert(x))
    .map((z) => ({ schluessel: z.ausrichtung, name: ausrichtungName(z.ausrichtung), w: z }))
  return (
    <Flaeche klasse="p w1" titel="Jahresertrag nach Ausrichtung" unter="Median, kWh je kWp und Jahr">
      <Rangbalken zeilen={zeilen} format={(x) => zahl(x)} formatLang={jahresertrag} einheit="kWh/kWp"
        beschreibung="Jahresertrag je kWp nach Ausrichtung" />
      <p className="fn">Ausrichtungen {ohneAnlage(a.kopf.mindestgruppe)} fehlen.</p>
    </Flaeche>
  )
}

function ErtragGegenSoll({ a }: { a: PhotovoltaikAntwort }) {
  const vorlaeufig = a.kopf.vorlaeufig ? a.kopf.juengster_monat : null
  return (
    <Flaeche klasse="p w2" titel="Ertrag gegen langjähriges Soll"
      unter="Median aus Ertrag geteilt durch die PVGIS-Erwartung des Standorts, in Prozent">
      <Monatsraster zellen={a.ertrag_gegen_soll.monate} vorlaeufig={vorlaeufig} beschreibung="Ertrag gegen Soll je Monat und Jahr" />
      <p className="fn">
        Das Soll rechnet eedc je Anlage aus PVGIS, mit Ausrichtung, Neigung und Horizont. Deshalb sind Standorte von Kiel
        bis Kärnten in einer Zahl vergleichbar: Sie zeigt das Wetter, nicht die Lage. Leere Felder:
        {' '}{wenigerAls(a.kopf.mindestgruppe)}{vorlaeufig ? `; der ${monatsname(vorlaeufig)} ist noch vorläufig` : ''}.
      </p>
    </Flaeche>
  )
}

/** Schritt A6: Sonnenschein des Jahres gegen das Mittel, Januar bis zum Ende des Jahres — die Reihe der gewählten Region,
 *  sonst Deutschland; als eigene Zeile, nie mit dem Ertrag verrechnet. */
function sonneMitWert(a: PhotovoltaikAntwort): boolean {
  return reiheSatz(a.quelle, a.sonnenschein.ohne_reihe ? a.filter.r : null) === null && a.sonnenschein.sonnenjahr !== null
}

function SonnenZeile({ a }: { a: PhotovoltaikAntwort }) {
  const s = a.sonnenschein
  const satz = reiheSatz(a.quelle, s.ohne_reihe ? a.filter.r : null)
  const w = s.sonnenjahr
  return (
    <Kennzeile name={`Sonnenschein ${s.jahr} gegen Mittel 1991–2020`}
      zusatz={satz === null && s.reihe ? `${reihenname(s.reihe)}${w ? `, Januar bis ${monatAllein(w.bis)}` : ''}` : undefined}>
      {satz !== null ? <span className="unter satz">{satz}</span> : w ? `${zahl(w.prozent)} %` : <span className="unter">–</span>}
    </Kennzeile>
  )
}

function Sonnenjahr({ a }: { a: PhotovoltaikAntwort }) {
  const s = a.ertrag_gegen_soll
  const jahr = s.jahre.find((j) => j.jahr === s.jahr) ?? null
  const fruehere = s.jahre.filter((j) => s.jahr !== null && j.jahr < s.jahr).slice(-2).reverse()
  const prozent = (x: number) => `${zahl(x)} %`
  const monat = (w: MonatsWert | null) => (w ? <>{monatAllein(w.monat)}, <WertZahl w={w} format={prozent} /></> : <WertZahl w={null} format={prozent} />)
  return (
    <Flaeche klasse="p w1" titel={`Sonnenjahr ${s.jahr ?? ''}`}
      unter={jahr ? <>Januar bis {monatAllein(jahr.bis)} gegen das Soll, Median der Anlagen mit jedem Monat</> : 'gegen das Soll'}>
      <div className="hero"><WertZahl w={jahr} format={(x) => <>{zahl(x)}<small>% des Solls</small></>} /></div>
      <div>
        {jahr && zahlOderLuecke(jahr) !== null ? <Kennzeile name="Anlagen"><WertAnzahl w={jahr} /></Kennzeile> : null}
        <Kennzeile name="Bester Monat">{monat(s.bester_monat)}</Kennzeile>
        <Kennzeile name="Schwächster Monat">{monat(s.schwaechster_monat)}</Kennzeile>
        {fruehere.map((j) => (
          <Kennzeile key={j.jahr} name={`Jahr ${j.jahr}`}><WertText w={j} format={prozent} /></Kennzeile>
        ))}
        <SonnenZeile a={a} />
      </div>
      {sonneMitWert(a) ? <Quellenzeile quelle={a.quelle} abgeleitet="Prozent" /> : null}
    </Flaeche>
  )
}

function Anlagengroesse({ a }: { a: PhotovoltaikAntwort }) {
  const markiert = new Set(a.anlagengroesse.markiert)
  return (
    <Flaeche titel="Anlagengröße" unter={a.filter.r ? `Zahl der Anlagen je Klasse, kWp — ${regionsname(a.filter.r)}` : 'Zahl der Anlagen je Klasse, kWp'}>
      <Saeulen
        saeulen={a.anlagengroesse.klassen.map((k) => ({ schluessel: k.klasse, name: k.name.replace(' kWp', ''), w: k, markiert: markiert.has(k.klasse) }))}
        format={(x) => anlagen(x)}
        anzahl
        beschreibung="Verteilung der Anlagengröße"
        hoehe={140}
      />
      <p className="fn">Die Säulen zeigen alle Größen{markiert.size ? '; die gewählte Größe ist hervorgehoben' : ''}.</p>
    </Flaeche>
  )
}

function NachInbetriebnahme({ a }: { a: PhotovoltaikAntwort }) {
  const zeilen: RangZeile[] = a.nach_inbetriebnahme.map((z) => ({ schluessel: z.klasse, name: z.name, w: z.lage }))
  return (
    <Flaeche titel="Jahresertrag nach Jahr der Inbetriebnahme" unter="Median, kWh je kWp und Jahr">
      <Rangbalken zeilen={zeilen} format={(x) => zahl(x)} formatLang={jahresertrag} einheit="kWh/kWp"
        beschreibung="Jahresertrag je kWp nach Jahr der Inbetriebnahme" />
      <p className="fn">
        Die Jahre sind verschiedene Anlagen, die Reihe ist kein Alterungsverlauf. Es steht jedes Jahr mit Anlagen.
      </p>
    </Flaeche>
  )
}

function Inhalt({ a }: { a: PhotovoltaikAntwort }) {
  return (
    <>
      <Kennzahlen a={a} />
      <div className="row">
        <Verteilung a={a} />
        <NachAusrichtung a={a} />
      </div>
      <div className="row">
        <ErtragGegenSoll a={a} />
        <Sonnenjahr a={a} />
      </div>
      <div className="g g2">
        <Anlagengroesse a={a} />
        <NachInbetriebnahme a={a} />
      </div>
    </>
  )
}

function gruppenTitel(a: PhotovoltaikAntwort): string | null {
  const teile: string[] = []
  if (a.filter.r) teile.push(regionsname(a.filter.r))
  const klasse = a.filter.optionen.groessen.find((k) => k.g === a.filter.g)
  if (klasse) teile.push(klasse.name)
  return teile.length ? teile.join(' · ') : null
}

export function Photovoltaik() {
  const { filter, setze, zuruecksetzen, anlageInAdresse } = useFilter()
  const [versuch, setVersuch] = useState(0)
  const zustand = useRoute<PhotovoltaikAntwort>('photovoltaik', filter, EIGENE_FILTER.photovoltaik, versuch)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  const gruppenname = a?.filter.optionen.groessen.find((k) => k.g === a.filter.g && k.status === 'zusammengelegt')?.name ?? null
  return (
    <Seitenrahmen
      titel="Photovoltaik"
      gruppe={a ? gruppenTitel(a) : null}
      gruppenname={gruppenname}
      lead="Wie viel Strom ein kWp bringt: nach Monat, Region, Ausrichtung und Jahr der Inbetriebnahme. Dazu der Vergleich mit dem langjährigen Soll."
      filterzeile={<Filterzeile antwort={a} filter={filter} setze={setze} eigene={EIGENE_FILTER.photovoltaik} />}
      zustand={zustand}
      anlageInAdresse={anlageInAdresse}
      zuruecksetzen={() => zuruecksetzen(EIGENE_FILTER.photovoltaik)}
      nochmal={() => setVersuch((v) => v + 1)}
    >
      {(antwort) => <Inhalt a={antwort} />}
    </Seitenrahmen>
  )
}
