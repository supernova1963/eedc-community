// Seite «Balkonkraftwerk»: Flächen nach der Antwort der Route `balkonkraftwerk` (backend/api/dz_balkonkraftwerk.py),
// Aufbau nach dem Mockup. Filter: Zeitraum und Klasse der Modulleistung (`b`); Region und Größe kennt die Seite nicht
// (sie bleiben in der Adresse für die anderen Seiten stehen). Die Seite zeigt, formatiert und setzt Balken; sie bildet
// keine Summe, keine Quote und keine Klasse. Kein höchster Monatswert (§2 Regel 6). Texte sind Entwürfe.
import { useState } from 'react'

import { useRoute } from '../api'
import { Rangbalken, type RangZeile } from '../diagramme/Balken'
import { Zahlkachel } from '../diagramme/Kachel'
import { Linie, type LinienPunkt } from '../diagramme/Linie'
import { Saeulen } from '../diagramme/Saeulen'
import { anlagen, energie, mitEinheit, monatsKuerzel, monatsname, zahl } from '../format'
import { regionsname } from '../regionen'
import { Filterzeile } from '../teile/Filterzeile'
import { Flaeche } from '../teile/Flaeche'
import { jeMonat } from '../teile/Lagezeilen'
import { Seitenrahmen } from '../teile/Seitenrahmen'
import { zeitraumText } from '../teile/Zeitraum'
import type { BalkonkraftwerkAntwort, Groesse, Wert } from '../typen'
import { EIGENE_FILTER, useFilter } from '../useFilter'
import { BALKONKRAFTWERK, WertAnzahl, WertText, WertZahl, durchschnitt, gezaehlteMonate, ohneAnlage, wenigerAls, zahlOderLuecke } from '../wert'

const kwh = (x: number) => mitEinheit(x, 'kWh', 1)
const jeKwp = (x: number) => mitEinheit(x, 'kWh/kWp', 1)

function monatsNr(monat: string): number {
  return Number(monat.slice(5, 7))
}

/** Kachel einer Lage über den Zeitraum: Median groß, im Fuß Durchschnitt und Anlagenzahl; ohne Monate bzw. ohne Vorjahr
 *  («Gesamt») ein Strich mit dem Grund. Über mehrere Monate das Mittel je Monat (Bau-Konzept §2 Regel 20). */
function LageKachel({ titel, g, einheit, vorjahr }: { titel: string; g: Groesse | null; einheit: string; vorjahr?: boolean }) {
  if (g === null) {
    return <Zahlkachel titel={titel} fuss="keine Monatswerte im Zeitraum"><span className="unter">—</span></Zahlkachel>
  }
  const w = vorjahr ? g.vorjahr : g.zeitraum
  if (w === null) {
    return <Zahlkachel titel={titel} fuss="über die ganze Zeit gibt es kein Vorjahr"><span className="unter">—</span></Zahlkachel>
  }
  const d = durchschnitt(w)
  return (
    <Zahlkachel titel={titel}
      fuss={<>{zahlOderLuecke(d) !== null ? <>Durchschnitt <WertZahl w={d} format={(x) => zahl(x, 1)} /> · </> : null}<WertAnzahl w={w} /></>}>
      <WertZahl w={w} format={(x) => <>{zahl(x, 1)}<small>{einheit}</small></>} />
    </Zahlkachel>
  )
}

function Kennzahlen({ a }: { a: BalkonkraftwerkAntwort }) {
  const k = a.kennzahlen
  const zr = a.filter.zeitraum
  const gm = gezaehlteMonate(k.erzeugt_kwh)
  const anteil = k.anteil.status !== 'unter_mindestgruppe' ? k.anteil : null
  return (
    <div className="g g6">
      <Zahlkachel titel="Anlagen mit Balkonkraftwerk" fuss={anteil ? `${zahl(anteil.n)} von ${anlagen(anteil.von ?? 0)}` : undefined}>
        <WertZahl w={k.anteil} format={(x) => <>{zahl(x, 1)}<small>%</small></>} />
      </Zahlkachel>
      <Zahlkachel titel={gm && zr.art !== 'monat' ? `Erzeugt seit ${monatsname(gm.erster)}` : `Erzeugt ${zeitraumText(zr)}`}
        fuss={<><WertAnzahl w={k.erzeugt_kwh} />{gm && gm.monate !== zr.monate ? <> · {zahl(gm.monate)} von {zahl(zr.monate)} Monaten</> : null}</>}>
        <WertZahl w={k.erzeugt_kwh} format={energie} />
      </Zahlkachel>
      <LageKachel titel={`${jeMonat(zr, 'Erzeugung je Gerät')}, Median`} g={k.erzeugung_je_geraet} einheit="kWh" />
      <LageKachel titel="Dasselbe im Vorjahr" g={k.erzeugung_je_geraet} einheit="kWh" vorjahr />
      <LageKachel titel={`${jeMonat(zr, 'Je kWp Modulleistung')}, Median`} g={k.ertrag_je_kwp} einheit="kWh/kWp" />
      <LageKachel titel="Je kWp im Vorjahr" g={k.ertrag_je_kwp} einheit="kWh/kWp" vorjahr />
    </div>
  )
}

function ErzeugungJeMonat({ a }: { a: BalkonkraftwerkAntwort }) {
  const jm = a.erzeugung_je_monat
  if (!jm) return null
  const saeulen = Array.from({ length: 12 }, (_, i) => {
    const e = jm.monate.find((x) => monatsNr(x.monat) === i + 1)
    return { schluessel: String(i + 1), name: monatsKuerzel(i + 1), w: e }
  }).filter((s) => s.w !== undefined)
  return (
    <Flaeche klasse="p w2" titel="Erzeugung je Monat" unter={`Median der Balkonkraftwerke ${jm.jahr}, kWh je Gerät`}>
      <Saeulen saeulen={saeulen} format={kwh} beschreibung={`Erzeugung der Balkonkraftwerke je Monat ${jm.jahr}`} />
      <p className="fn">Die Monatswerte der Balkonkraftwerke sendet eedc getrennt von der Dachanlage.</p>
    </Flaeche>
  )
}

/** Nur Zeilen mit Wert; die Zahl der Regionen ohne Wert nennt die Antwort (`regionen_ohne_wert`), die Seite zählt nicht. */
function Verbreitung({ a }: { a: BalkonkraftwerkAntwort }) {
  const v = a.verbreitung_nach_region
  const nachWert = (x: Wert) => zahlOderLuecke(x) ?? -1
  const zeilen: RangZeile[] = v.regionen
    .filter((z) => zahlOderLuecke(z) !== null)
    .sort((x, y) => nachWert(y) - nachWert(x))
    .map((z) => ({ schluessel: z.region, name: regionsname(z.region), w: z }))
  const uebrige = v.uebrige && zahlOderLuecke(v.uebrige) !== null ? v.uebrige : null
  if (uebrige) zeilen.push({ schluessel: 'uebrige', name: 'übrige', w: uebrige, gedaempft: true })
  const ohne = v.regionen_ohne_wert
  return (
    <Flaeche klasse="p w1" titel="Verbreitung nach Region" unter="Anteil der Anlagen mit Balkonkraftwerk">
      <Rangbalken zeilen={zeilen} format={(x) => zahl(x, 1)} formatLang={(x) => mitEinheit(x, '%', 1)} einheit="%"
        beschreibung="Anteil der Anlagen mit Balkonkraftwerk je Region" />
      <p className="fn">
        «Anl.» ist die Zahl der Anlagen mit Balkonkraftwerk{uebrige ? `; «übrige» fasst ${zahl(uebrige.regionen)} kleine Regionen zusammen` : ''}.
        {ohne > 0 ? ` ${ohne === 1 ? 'Eine Region hat' : `${zahl(ohne)} Regionen haben`} ${wenigerAls(a.kopf.mindestgruppe, BALKONKRAFTWERK)} und ${ohne === 1 ? 'steht' : 'stehen'} hier ohne Wert.` : ''}
      </p>
    </Flaeche>
  )
}

function BalkonGegenDach({ a }: { a: BalkonkraftwerkAntwort }) {
  const bd = a.balkon_gegen_dach
  if (!bd) return null
  const punkte: LinienPunkt[] = Array.from({ length: 12 }, (_, i) => {
    const e = bd.monate.find((x) => monatsNr(x.monat) === i + 1)
    return { x: monatsKuerzel(i + 1), titel: `${monatsKuerzel(i + 1)} ${bd.jahr}`, werte: { balkon: e?.balkon, dach: e?.dach } }
  })
  return (
    <Flaeche klasse="p w2" titel="Ertrag je kWp: Balkon gegen Dach"
      unter={`Median, kWh je kWp und Monat ${bd.jahr}. Dachanlagen sind Anlagen ohne Balkonkraftwerk — bei Anlagen mit Balkonkraftwerk enthält der gemeldete Ertrag dessen Erzeugung.`}>
      <div className="leg">
        <span><i className="key c1" />Balkonkraftwerke, je kWp Modulleistung</span>
        <span><i className="key" />Dachanlagen</span>
      </div>
      <Linie
        punkte={punkte}
        reihen={[{ schluessel: 'balkon', name: 'Balkonkraftwerke', farbe: 'c1' }, { schluessel: 'dach', name: 'Dachanlagen', farbe: 'akt' }]}
        format={jeKwp}
        beschreibung={`Ertrag je kWp von Balkonkraftwerken und Dachanlagen je Monat ${bd.jahr}`}
      />
      <p className="fn">Ein Monat {ohneAnlage(a.kopf.mindestgruppe)} bleibt eine Lücke in der Linie.</p>
    </Flaeche>
  )
}

function AlleinOderZusaetzlich({ a }: { a: BalkonkraftwerkAntwort }) {
  const z = a.allein_oder_zusaetzlich
  const nur = zahlOderLuecke(z.nur_balkonkraftwerk)
  const dazu = zahlOderLuecke(z.zusaetzlich)
  return (
    <Flaeche klasse="p w1" titel="Allein oder zusätzlich"
      unter="«Nur Balkonkraftwerk»: die Leistung der Anlage ist nicht größer als die Modulleistung des Balkonkraftwerks (auf eine Stelle in kWp gerundet)">
      {nur !== null && dazu !== null ? (
        <div className="segbar" role="img" aria-label={`Nur Balkonkraftwerk ${anlagen(nur)}, zusätzlich zur Dachanlage ${anlagen(dazu)}`}>
          <div className="nur" style={{ flex: nur }}>{zahl(nur)}</div>
          <div className="dazu" style={{ flex: dazu }}>{zahl(dazu)}</div>
        </div>
      ) : null}
      <div className="leg"><span><i className="sw c1" />nur Balkonkraftwerk</span><span><i className="sw c2" />zusätzlich zur Dachanlage</span></div>
      <div>
        <div className="stat"><span>Nur Balkonkraftwerk</span><b><WertText w={z.nur_balkonkraftwerk} format={(x) => anlagen(x)} mitAnzahl={false} /></b></div>
        <div className="stat"><span>Zusätzlich zur Dachanlage</span><b><WertText w={z.zusaetzlich} format={(x) => anlagen(x)} mitAnzahl={false} /></b></div>
        <div className="stat"><span>Ohne Angabe der Modulleistung</span><b><WertText w={z.ohne_angabe} format={(x) => anlagen(x)} mitAnzahl={false} /></b></div>
      </div>
    </Flaeche>
  )
}

function NachGroesse({ a }: { a: BalkonkraftwerkAntwort }) {
  const g = a.nach_groesse
  const zeilen: RangZeile[] = g.klassen.map((k) => ({ schluessel: k.klasse, name: k.name, w: k, hervor: g.markiert.includes(k.klasse) }))
  zeilen.push({ schluessel: 'ohne', name: 'ohne Angabe', w: g.ohne_angabe, gedaempft: true })
  return (
    <Flaeche titel="Nach Größe" unter="Zahl der Geräte je Klasse der Modulleistung">
      <Rangbalken zeilen={zeilen} format={(x) => zahl(x)} formatLang={(x) => anlagen(x)} einheit="Geräte" wertIstAnzahl
        beschreibung="Geräte je Klasse der Modulleistung" />
      <p className="fn">
        Die Klassen folgen der Modulleistung. Das Recht begrenzt die Module auf 2 000 Watt-Peak und den Wechselrichter auf
        800 Voltampere; «bis 800 Wp» heißt: Module nicht größer als der erlaubte Wechselrichter.
      </p>
    </Flaeche>
  )
}

function Inhalt({ a }: { a: BalkonkraftwerkAntwort }) {
  return (
    <>
      <Kennzahlen a={a} />
      <div className="row">
        <ErzeugungJeMonat a={a} />
        <Verbreitung a={a} />
      </div>
      <div className="row">
        <BalkonGegenDach a={a} />
        <AlleinOderZusaetzlich a={a} />
      </div>
      <div className="g g2">
        <NachGroesse a={a} />
      </div>
    </>
  )
}

export function Balkonkraftwerk() {
  const { filter, setze, zuruecksetzen, anlageInAdresse } = useFilter()
  const [versuch, setVersuch] = useState(0)
  const zustand = useRoute<BalkonkraftwerkAntwort>('balkonkraftwerk', filter, EIGENE_FILTER.balkonkraftwerk, versuch)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  const klasse = a?.filter.optionen.klassen.find((k) => k.b === a.filter.b) ?? null
  return (
    <Seitenrahmen
      titel="Balkonkraftwerk"
      gruppe={klasse ? `Module ${klasse.name}` : null}
      gruppenname={klasse?.status === 'zusammengelegt' ? klasse.name : null}
      lead="Was ein Steckersolargerät im Jahr bringt, wie viel je kWp Modulleistung und wie es sich gegen eine Dachanlage schlägt. Gemessen an echten Geräten, nicht nach Datenblatt."
      filterzeile={<Filterzeile antwort={a} filter={filter} setze={setze} eigene={EIGENE_FILTER.balkonkraftwerk} />}
      zustand={zustand}
      anlageInAdresse={anlageInAdresse}
      zuruecksetzen={() => zuruecksetzen(EIGENE_FILTER.balkonkraftwerk)}
      nochmal={() => setVersuch((v) => v + 1)}
    >
      {(antwort) => <Inhalt a={antwort} />}
    </Seitenrahmen>
  )
}
