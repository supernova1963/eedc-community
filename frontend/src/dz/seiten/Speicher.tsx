// Seite «Speicher»: Flächen nach der Antwort der Route `speicher` (backend/api/dz_speicher.py), Aufbau nach dem Mockup.
// Filter: Zeitraum und Klasse der Kapazität (`k`); Region und Größe kennt die Seite nicht (sie bleiben in der Adresse
// für die anderen Seiten stehen). Die Seite zeigt, formatiert und setzt Balken; sie bildet keine Summe, keine Quote und
// keine Klasse. Kein größter und kein kleinster Speicher, kein höchster oder niedrigster Wirkungsgrad (§2 Regel 6), kein
// «Entladen zu geladen» aus Summen. Texte sind Entwürfe (Bau-Konzept §2 Regel 10).
import { useState } from 'react'

import { useRoute } from '../api'
import { Spanne } from '../diagramme/Balken'
import { Kennzeile, Zahlkachel } from '../diagramme/Kachel'
import { Linie, type LinienPunkt, type LinienReihe } from '../diagramme/Linie'
import { Saeulen } from '../diagramme/Saeulen'
import { anlagen, energie, monatsKuerzel, monatsname, prozent, zahl } from '../format'
import { Filterzeile } from '../teile/Filterzeile'
import { Flaeche } from '../teile/Flaeche'
import { MedianZeile, OhneWertJeAnlage, WertKachel, jahresgangPunkte, jahresgangReihen, jeAnlage, jeMonat } from '../teile/Lagezeilen'
import { Seitenrahmen } from '../teile/Seitenrahmen'
import { zeitraumText } from '../teile/Zeitraum'
import type { MonatsWert, SpeicherAntwort, Wert } from '../typen'
import { EIGENE_FILTER, useFilter, type FilterWechsel } from '../useFilter'
import { WertAnzahl, WertN, WertText, WertZahl, durchschnitt, gezaehlteMonate, lageWerte, ohneAnlage, useMindestgruppe, zahlOderLuecke } from '../wert'

const kwh1 = (x: number) => zahl(x, 1)
const proz = (x: number) => prozent(x, 1)

function monatsNr(monat: string): number {
  return Number(monat.slice(5, 7))
}

function Kennzahlen({ a }: { a: SpeicherAntwort }) {
  const k = a.kennzahlen
  const zr = a.filter.zeitraum
  const anteil = k.anteil.status !== 'unter_mindestgruppe' ? k.anteil : null
  const l = lageWerte(k.kapazitaet_kwh.lage)
  const gm = gezaehlteMonate(k.geladen_kwh)
  return (
    <div className="g g6">
      <Zahlkachel titel="Anlagen mit Speicher" fuss={anteil ? `${zahl(anteil.n)} von ${anlagen(anteil.von ?? 0)}` : undefined}>
        <WertZahl w={k.anteil} format={(x) => <>{zahl(x, 1)}<small>%</small></>} />
      </Zahlkachel>
      <WertKachel titel="Kapazität, Median" w={k.kapazitaet_kwh.lage} format={kwh1} einheit="kWh" />
      <Zahlkachel titel="Mittlere Hälfte" fuss={l?.q1 !== undefined ? 'unteres bis oberes Viertel der Anlagen' : `ab ${a.kopf.quartile_ab} Anlagen`}>
        {l && l.q1 !== undefined && l.q3 !== undefined
          ? <span className="zahl">{zahl(l.q1, 1)}–{zahl(l.q3, 1)}<small>kWh</small></span>
          : <span className="unter">—</span>}
      </Zahlkachel>
      <WertKachel titel="Speicher je kWp, Median" w={k.speicher_je_kwp} format={(x) => zahl(x, 2)} einheit="kWh/kWp" />
      <Zahlkachel titel="Kapazität zusammen" fuss={<WertAnzahl w={k.kapazitaet_kwh.summe} />}>
        <WertZahl w={k.kapazitaet_kwh.summe} format={(x) => <>{zahl(x)}<small>kWh</small></>} />
      </Zahlkachel>
      <Zahlkachel titel={gm && zr.art !== 'monat' ? `Geladen seit ${monatsname(gm.erster)}` : `Geladen ${zeitraumText(zr)}`}
        fuss={<><WertAnzahl w={k.geladen_kwh} />
          {gm && gm.monate !== zr.monate ? <> · {zahl(gm.monate)} von {zahl(zr.monate)} Monaten</> : null}
          <br />entladen <WertText w={k.entladen_kwh} format={energie} /></>}>
        <WertZahl w={k.geladen_kwh} format={energie} />
      </Zahlkachel>
      <Netzladung a={a} />
    </div>
  )
}

/** Netzladung des Speichers (Bau-Konzept §2 Regel 22): Anteil der Anlagen mit mindestens einem Monat Netzladung und je
 *  Anlage die Netzladung geteilt durch die Ladung über die Monate mit Netzladung — der Median, mit der mittleren Hälfte,
 *  wenn die Antwort sie trägt; kein Durchschnitt. */
function Netzladung({ a }: { a: SpeicherAntwort }) {
  const n = a.kennzahlen.netzladung
  if (n === null) return null
  const anteil = n.anteil.status !== 'unter_mindestgruppe' ? n.anteil : null
  const w = n.anteil_an_ladung?.zeitraum ?? null
  const l = lageWerte(w)
  return (
    <>
      <Zahlkachel titel="Anlagen mit Netzladung" fuss={anteil ? `${zahl(anteil.n)} von ${anlagen(anteil.von ?? 0)}` : undefined}>
        <WertZahl w={n.anteil} format={(x) => <>{zahl(x, 1)}<small>%</small></>} />
      </Zahlkachel>
      <Zahlkachel titel="Anteil der Netzladung an der Ladung"
        fuss={<>in Monaten mit Netzladung{zahlOderLuecke(w) !== null ? <> · <WertAnzahl w={w} /></> : null}
          {l && l.q1 !== undefined && l.q3 !== undefined ? <><br />mittlere Hälfte {proz(l.q1)} bis {proz(l.q3)}</> : null}</>}>
        <WertZahl w={w} format={(x) => <>{zahl(x, 1)}<small>% Median</small></>} />
      </Zahlkachel>
    </>
  )
}

/** Zelle einer Lage in der Tabelle: Median, darunter der Durchschnitt klein. */
function LageZelle({ w, format }: { w: Wert | null; format: (x: number) => string }) {
  const d = durchschnitt(w)
  return (
    <>
      <WertZahl w={w} format={format} />
      {zahlOderLuecke(d) !== null ? <small className="tb-zus">Durchschnitt <WertZahl w={d} format={format} /></small> : null}
    </>
  )
}

function NachKapazitaet({ a, zu12 }: { a: SpeicherAntwort; zu12: () => void }) {
  const n = a.nach_kapazitaet
  const zr = a.filter.zeitraum
  const ohne = n.klassen.every((k) => k.wirkungsgrad === null)
  return (
    <Flaeche klasse="p w2" titel="Wirkungsgrad und Zyklen nach Größe" unter={`${jeAnlage(zr, 'je Klasse der Kapazität')} ${zeitraumText(zr)}`}>
      {ohne ? <OhneWertJeAnlage zu12={zu12} /> : null}
      <div className="tbx">
        <table className="tb">
          <thead>
            <tr>
              <th>Kapazität</th><th className="num">Anlagen</th><th className="num">Wirkungsgrad</th><th className="num">Anl.</th>
              <th className="num">{jeMonat(zr, 'Vollzyklen')}</th><th className="num">Anl.</th>
            </tr>
          </thead>
          <tbody>
            {n.klassen.map((k) => (
              <tr key={k.klasse} className={n.markiert.includes(k.klasse) ? 'hervor' : undefined}>
                <td>{k.name}</td>
                <td className="num"><WertZahl w={k.anlagen} format={(x) => zahl(x)} /></td>
                <td className="num">{k.wirkungsgrad ? <LageZelle w={k.wirkungsgrad} format={proz} /> : '—'}</td>
                <td className="num dim"><WertN w={k.wirkungsgrad} /></td>
                <td className="num">{k.zyklen ? <LageZelle w={k.zyklen} format={kwh1} /> : '—'}</td>
                <td className="num dim"><WertN w={k.zyklen} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="fn">
        Vollzyklen sind eine Näherung: Entladung geteilt durch die Kapazität. Der Wirkungsgrad enthält bei wechselstromseitig
        angeschlossenen Speichern zwei Wandlungen, bei gleichstromseitig angeschlossenen keine. Ein Wert außerhalb von 50 bis
        100 % zählt nicht.
      </p>
    </Flaeche>
  )
}

function Kapazitaet({ a }: { a: SpeicherAntwort }) {
  const v = a.kapazitaet_verteilung
  return (
    <Flaeche klasse="p w1" titel="Kapazität" unter="Zahl der Anlagen je Klasse, kWh">
      <Saeulen
        saeulen={v.klassen.map((k) => ({ schluessel: k.klasse, name: k.name.replace(' kWh', ''), w: k, markiert: v.markiert.includes(k.klasse) }))}
        format={(x) => anlagen(x)}
        anzahl
        beschreibung="Verteilung der Speicherkapazität"
      />
      <p className="fn">
        Die Säulen zeigen alle Anlagen mit Speicher{v.markiert.length ? '; die gewählte Klasse ist hervorgehoben' : ''}.
      </p>
    </Flaeche>
  )
}

const LINIEN_FARBEN = ['mute', 'c1', 'c2', 'c3'] as const

function AutarkieNachSpeicher({ a }: { a: SpeicherAntwort }) {
  const m = useMindestgruppe()
  const an = a.autarkie_nach_speicher
  if (!an) return null
  const reihen: LinienReihe[] = an.linien.map((l, i) => ({ schluessel: l.klasse, name: l.name, farbe: LINIEN_FARBEN[i % 4] }))
  const punkte: LinienPunkt[] = Array.from({ length: 12 }, (_, i) => ({
    x: monatsKuerzel(i + 1),
    titel: `${monatsKuerzel(i + 1)} ${an.jahr}`,
    werte: Object.fromEntries(an.linien.map((l) => [l.klasse, l.monate.find((e: MonatsWert) => monatsNr(e.monat) === i + 1)])),
  }))
  return (
    <Flaeche klasse="p w2" titel="Autarkie im Jahresgang nach Speichergröße"
      unter={`Median der Autarkie ${an.jahr} in Prozent, Anlagen gruppiert nach kWh Speicher je kWp`}>
      <div className="leg">
        {reihen.map((r) => <span key={r.schluessel}><i className={`key ${r.farbe}`} />{r.name}</span>)}
      </div>
      <Linie punkte={punkte} reihen={reihen} format={(x) => prozent(x, 1)} beschreibung={`Autarkie je Monat ${an.jahr} nach Speicher je kWp`} />
      <p className="fn">
        Alle Anlagen, auch ohne Speicher; die Autarkie ist der Wert, den eedc je Monat sendet. Eine Linie je Klasse mit
        Anlagen; ein Monat {ohneAnlage(m)} bleibt eine Lücke.
      </p>
    </Flaeche>
  )
}

function Wirkungsgrad({ a, zu12 }: { a: SpeicherAntwort; zu12: () => void }) {
  const zr = a.filter.zeitraum
  const g = a.kennzahlen.wirkungsgrad
  const z = a.kennzahlen.zyklen
  return (
    <Flaeche klasse="p w1" titel={`Wirkungsgrad ${zeitraumText(zr)}`} unter={jeAnlage(zr, 'Entladen geteilt durch geladen')}>
      {g === null ? <OhneWertJeAnlage zu12={zu12} /> : (
        <>
          <div className="hero"><WertZahl w={g.zeitraum} format={(x) => <>{zahl(x, 1)}<small>% Median</small></>} /></div>
          <Spanne w={g.zeitraum} format={proz} beschreibung="Wirkungsgrad" quartileAb={a.kopf.quartile_ab} />
          <div>
            <Kennzeile name="Durchschnitt"><WertText w={durchschnitt(g.zeitraum)} format={proz} mitAnzahl={false} /></Kennzeile>
            {g.vorjahr !== null ? <Kennzeile name="Vorjahr, Median"><WertText w={g.vorjahr} format={proz} /></Kennzeile> : null}
            <Kennzeile name="Außerhalb von 50 bis 100 %" zusatz="zählen nicht"><WertZahl w={g.ausserhalb} format={(x) => anlagen(x)} /></Kennzeile>
            {z ? <MedianZeile name={jeMonat(zr, 'Vollzyklen')} w={z.zeitraum} format={kwh1} /> : null}
          </div>
        </>
      )}
    </Flaeche>
  )
}

function JeMonat({ a }: { a: SpeicherAntwort }) {
  const { wirkungsgrad, zyklen } = a.je_monat
  return (
    <div className="g g2">
      {wirkungsgrad ? (
        <Flaeche titel="Wirkungsgrad je Monat" unter={`Median der Anlagen mit Speicher, ${wirkungsgrad.jahr} gegen ${wirkungsgrad.vorjahr}`}>
          <Linie punkte={jahresgangPunkte(wirkungsgrad)} reihen={jahresgangReihen(wirkungsgrad)} format={proz}
            beschreibung={`Wirkungsgrad je Monat, ${wirkungsgrad.jahr} gegen ${wirkungsgrad.vorjahr}`} />
          <p className="fn">Ein Monat {ohneAnlage(a.kopf.mindestgruppe)} bleibt eine Lücke in der Linie.</p>
        </Flaeche>
      ) : null}
      {zyklen ? (
        <Flaeche titel="Vollzyklen je Monat" unter={`Median der Anlagen mit Speicher, ${zyklen.jahr} gegen ${zyklen.vorjahr}`}>
          <Linie punkte={jahresgangPunkte(zyklen)} reihen={jahresgangReihen(zyklen)} format={kwh1}
            beschreibung={`Vollzyklen je Monat, ${zyklen.jahr} gegen ${zyklen.vorjahr}`} />
          <p className="fn">Eine Näherung aus Entladung und Kapazität; eedc sendet keine Zyklen.</p>
        </Flaeche>
      ) : null}
    </div>
  )
}

function Inhalt({ a, setze }: { a: SpeicherAntwort; setze: (w: FilterWechsel) => void }) {
  const zu12 = () => setze({ z: '12m' })
  return (
    <>
      <Kennzahlen a={a} />
      <div className="row">
        <NachKapazitaet a={a} zu12={zu12} />
        <Kapazitaet a={a} />
      </div>
      <div className="row">
        <AutarkieNachSpeicher a={a} />
        <Wirkungsgrad a={a} zu12={zu12} />
      </div>
      <JeMonat a={a} />
    </>
  )
}

export function Speicher() {
  const { filter, setze, zuruecksetzen, anlageInAdresse } = useFilter()
  const [versuch, setVersuch] = useState(0)
  const zustand = useRoute<SpeicherAntwort>('speicher', filter, EIGENE_FILTER.speicher, versuch)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  const klasse = a?.filter.optionen.klassen.find((k) => k.k === a.filter.k) ?? null
  return (
    <Seitenrahmen
      titel="Speicher"
      gruppe={klasse ? `Kapazität ${klasse.name}` : null}
      gruppenname={klasse?.status === 'zusammengelegt' ? klasse.name : null}
      lead="Wie groß die Speicher sind, wie oft sie durchlaufen, was sie von der geladenen Energie zurückgeben und was sie für die Autarkie bringen."
      filterzeile={<Filterzeile antwort={a} filter={filter} setze={setze} eigene={EIGENE_FILTER.speicher} />}
      zustand={zustand}
      anlageInAdresse={anlageInAdresse}
      zuruecksetzen={() => zuruecksetzen(EIGENE_FILTER.speicher)}
      nochmal={() => setVersuch((v) => v + 1)}
    >
      {(antwort) => <Inhalt a={antwort} setze={setze} />}
    </Seitenrahmen>
  )
}

