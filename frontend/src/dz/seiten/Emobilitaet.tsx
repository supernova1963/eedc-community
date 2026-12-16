// Seite «E-Mobilität»: Flächen nach der Antwort der Route `emobilitaet` (backend/api/dz_emobilitaet.py), Aufbau nach dem
// Mockup. Filter: nur der Zeitraum (die Fahrleistung steht als Fläche). Zwei Gruppen: Anlagen mit E-Auto und Anlagen mit
// Wallbox. Kein Anteil «aus PV» aus Summen, keine «unterwegs geladen»-Fläche, keine Rückspeisung aus dem Auto; die Seite
// rechnet und zählt nichts. Texte sind Entwürfe (Bau-Konzept §2 Regel 10).
import { useState, type ReactNode } from 'react'

import { useRoute } from '../api'
import { Zahlkachel } from '../diagramme/Kachel'
import { Linie } from '../diagramme/Linie'
import { anlagen, energie, mitEinheit, prozent, zahl } from '../format'
import { Filterzeile } from '../teile/Filterzeile'
import { Flaeche } from '../teile/Flaeche'
import { LageKachel, MedianZeile, OhneWertJeAnlage, jahresgangPunkte, jahresgangReihen, jeAnlage, jeMonat } from '../teile/Lagezeilen'
import { Seitenrahmen } from '../teile/Seitenrahmen'
import { zeitraumText } from '../teile/Zeitraum'
import type { EmobilitaetAntwort, Jahresgang, Wert, Zeitraum } from '../typen'
import { EIGENE_FILTER, useFilter, type FilterWechsel } from '../useFilter'
import { WertAnzahl, WertN, WertText, WertZahl, durchschnitt, gezaehlteMonate, ohneAnlage, zahlOderLuecke } from '../wert'

const proz = (x: number) => prozent(x, 1)
const kwh = (x: number) => mitEinheit(x, 'kWh')
const kwh1 = (x: number) => mitEinheit(x, 'kWh', 1)
const je100 = (x: number) => mitEinheit(x, 'kWh/100 km', 1)

function AnteilKachel({ titel, w }: { titel: string; w: Wert }) {
  const g = w.status !== 'unter_mindestgruppe' ? w : null
  return (
    <Zahlkachel titel={titel} fuss={g ? `${zahl(g.n)} von ${anlagen(g.von ?? 0)}` : undefined}>
      <WertZahl w={w} format={(x) => <>{zahl(x, 1)}<small>%</small></>} />
    </Zahlkachel>
  )
}

function SummenKachel({ titel, w, zr, format, zusatz }: { titel: string; w: Wert; zr: Zeitraum; format: (x: number) => string; zusatz?: ReactNode }) {
  const gm = gezaehlteMonate(w)
  return (
    <Zahlkachel titel={gm && zr.art !== 'monat' ? `${titel}, gezeigte Monate` : `${titel} ${zeitraumText(zr)}`}
      fuss={<><WertAnzahl w={w} />{gm && gm.monate !== zr.monate ? <> · {zahl(gm.monate)} von {zahl(zr.monate)} Monaten</> : null}{zusatz}</>}>
      <WertZahl w={w} format={format} />
    </Zahlkachel>
  )
}

function Kennzahlen({ a }: { a: EmobilitaetAntwort }) {
  const k = a.kennzahlen
  const zr = a.filter.zeitraum
  return (
    <div className="g g6">
      <AnteilKachel titel="Anlagen mit E-Auto" w={k.anteil_eauto} />
      <AnteilKachel titel="Anlagen mit Wallbox" w={k.anteil_wallbox} />
      <SummenKachel titel="Elektrisch gefahren" w={k.km} zr={zr} format={(x) => mitEinheit(x, 'km')} />
      <SummenKachel titel="An der Wallbox geladen" w={k.ladung_wallbox_kwh} zr={zr} format={energie}
        zusatz={<><br />Ladung der E-Autos <WertText w={k.ladung_eauto_kwh} format={energie} /></>} />
      <LageKachel titel={`${jeMonat(zr, 'Fahrleistung je Anlage')} ${zeitraumText(zr)}`} g={k.km_je_anlage} format={(x) => zahl(x)} einheit="km" />
      <LageKachel titel={`${jeMonat(zr, 'Ladung an der Wallbox je Anlage')} ${zeitraumText(zr)}`} g={k.ladung_wallbox_kwh_je_anlage} format={(x) => zahl(x)} einheit="kWh" />
    </div>
  )
}

function NachFahrleistung({ a, zu12 }: { a: EmobilitaetAntwort; zu12: () => void }) {
  const zr = a.filter.zeitraum
  const klassen = a.nach_fahrleistung.klassen
  const ohne = klassen.every((k) => k.pv_anteil_eauto === null)
  const zelle = (w: Wert | null, format: (x: number) => string) => (w === null ? '—' : (
    <>
      <WertZahl w={w} format={format} />
      {zahlOderLuecke(durchschnitt(w)) !== null ? <small className="tb-zus">Durchschnitt <WertZahl w={durchschnitt(w)} format={format} /></small> : null}
      {zahlOderLuecke(w) !== null ? <small className="tb-zus"><WertN w={w} /> mit Wert</small> : null}
    </>
  ))
  return (
    <Flaeche titel="Nach Fahrleistung" unter={jeAnlage(zr, `PV-Anteil und Verbrauch ${zeitraumText(zr)}`)}>
      {ohne ? <OhneWertJeAnlage zu12={zu12} /> : null}
      <div className="tbx">
        <table className="tb">
          <thead>
            <tr><th>km im Monat</th><th className="num">Anlagen</th><th className="num">aus PV</th><th className="num">kWh/100 km</th></tr>
          </thead>
          <tbody>
            {klassen.map((k) => (
              <tr key={k.klasse}>
                <td>{k.name}</td>
                <td className="num"><WertZahl w={k.anlagen} format={(x) => zahl(x)} /></td>
                <td className="num">{zelle(k.pv_anteil_eauto, proz)}</td>
                <td className="num">{zelle(k.verbrauch_je_100km, (x) => zahl(x, 1))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="fn">
        Die Fahrleistung einer Anlage ist der Durchschnitt ihrer Monate mit gefahrenen Kilometern. Die Tabelle zeigt jede
        Klasse mit Anlagen.
      </p>
    </Flaeche>
  )
}

function Ladung({ a, zu12 }: { a: EmobilitaetAntwort; zu12: () => void }) {
  const k = a.kennzahlen
  const zr = a.filter.zeitraum
  const z = (g: { zeitraum: Wert } | null) => (g ? g.zeitraum : null)
  return (
    <Flaeche titel={`Ladung ${zeitraumText(zr)}`} unter={jeAnlage(zr, 'Je Anlage')}>
      {k.ladung_wallbox_kwh_je_anlage === null ? <OhneWertJeAnlage zu12={zu12} /> : (
        <div>
          <MedianZeile name={jeMonat(zr, 'Ladung des E-Autos')} w={z(k.ladung_eauto_kwh_je_anlage)} format={kwh} />
          <MedianZeile name="Davon aus PV" w={z(k.pv_anteil_eauto)} format={proz} />
          <MedianZeile name={jeMonat(zr, 'Ladung an der Wallbox')} w={z(k.ladung_wallbox_kwh_je_anlage)} format={kwh} />
          <MedianZeile name="Davon aus PV" w={z(k.pv_anteil_wallbox)} format={proz} zusatz="an der Wallbox" />
          <MedianZeile name="Verbrauch je 100 km" w={z(k.verbrauch_je_100km)} format={kwh1} />
        </div>
      )}
    </Flaeche>
  )
}

function Ladevorgaenge({ a, zu12 }: { a: EmobilitaetAntwort; zu12: () => void }) {
  const k = a.kennzahlen
  const zr = a.filter.zeitraum
  return (
    <Flaeche titel={`Ladevorgänge ${zeitraumText(zr)}`} unter={jeAnlage(zr, 'An der Wallbox')}>
      {k.ladevorgaenge === null || k.energie_je_ladevorgang_kwh === null ? <OhneWertJeAnlage zu12={zu12} /> : (
        <div>
          <MedianZeile name={jeMonat(zr, 'Ladevorgänge')} w={k.ladevorgaenge.zeitraum} format={(x) => zahl(x)} />
          <MedianZeile name="Energie je Ladevorgang" w={k.energie_je_ladevorgang_kwh.zeitraum} format={kwh1} />
        </div>
      )}
      <p className="fn">Die Zahl der Ladevorgänge sendet eedc für die Wallbox.</p>
    </Flaeche>
  )
}

function Jahresgangflaeche({ titel, unter, jg, format, klasse, fn }: {
  titel: string; unter: string; jg: Jahresgang | null; format: (x: number) => string; klasse: string; fn: string
}) {
  if (!jg) return null
  return (
    <Flaeche klasse={klasse} titel={titel} unter={`${unter}, ${jg.jahr} gegen ${jg.vorjahr}`}>
      <div className="leg"><span><i className="key" />{jg.jahr}</span><span><i className="key mute" />{jg.vorjahr}</span></div>
      <Linie punkte={jahresgangPunkte(jg)} reihen={jahresgangReihen(jg)} format={format} beschreibung={`${titel}, ${jg.jahr} gegen ${jg.vorjahr}`} />
      <p className="fn">{fn}</p>
    </Flaeche>
  )
}

function Inhalt({ a, setze }: { a: EmobilitaetAntwort; setze: (w: FilterWechsel) => void }) {
  const zu12 = () => setze({ z: '12m' })
  const m = a.kopf.mindestgruppe
  const lv = a.ladevorgaenge_je_monat
  return (
    <>
      <Kennzahlen a={a} />
      <div className="g g3">
        <NachFahrleistung a={a} zu12={zu12} />
        <Ladung a={a} zu12={zu12} />
        <Ladevorgaenge a={a} zu12={zu12} />
      </div>
      <div className="row">
        <Jahresgangflaeche klasse="p w2" titel="Anteil Sonne an der Wallbox im Jahresgang" unter="Median der Anlagen mit Wallbox je Monat, in Prozent"
          jg={a.pv_anteil_wallbox_je_monat} format={proz}
          fn={`Ein Teil der Anlagen meldet durchgehend 0 %. Ob dort nicht aus PV geladen oder der PV-Anteil nicht gemessen wird, ist nicht unterscheidbar. Ein Monat ${ohneAnlage(m)} bleibt eine Lücke.`} />
        <Jahresgangflaeche klasse="p w1" titel="Verbrauch je 100 km" unter="Median je Monat, kWh"
          jg={a.verbrauch_je_monat} format={je100}
          fn="Gerechnet aus der Ladung (zu Hause an der Wallbox, dazu unterwegs) und den gefahrenen Kilometern, mit Ladeverlusten." />
      </div>
      <div className="g g2">
        <Jahresgangflaeche klasse="p" titel="Ladevorgänge je Monat" unter="Median der Anlagen mit Wallbox"
          jg={lv.ladevorgaenge} format={(x) => zahl(x)} fn={`Ein Monat ${ohneAnlage(m)} bleibt eine Lücke.`} />
        <Jahresgangflaeche klasse="p" titel="Energie je Ladevorgang" unter="Median der Anlagen mit Wallbox, kWh"
          jg={lv.energie_je_ladevorgang} format={kwh1} fn="Ladung an der Wallbox geteilt durch die Zahl der Ladevorgänge." />
      </div>
    </>
  )
}

export function Emobilitaet() {
  const { filter, setze, zuruecksetzen, anlageInAdresse } = useFilter()
  const [versuch, setVersuch] = useState(0)
  const zustand = useRoute<EmobilitaetAntwort>('emobilitaet', filter, EIGENE_FILTER.emobilitaet, versuch)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  return (
    <Seitenrahmen
      titel="E-Mobilität"
      gruppe={null}
      gruppenname={null}
      lead="Wie viel Sonne im Akku landet, was ein E-Auto im Alltag auf 100 km braucht und wie oft geladen wird. eedc sendet nur privat genutzte Fahrzeuge, Dienstwagen sind ausgenommen."
      filterzeile={<Filterzeile antwort={a} filter={filter} setze={setze} eigene={EIGENE_FILTER.emobilitaet} />}
      zustand={zustand}
      anlageInAdresse={anlageInAdresse}
      zuruecksetzen={() => zuruecksetzen(EIGENE_FILTER.emobilitaet)}
      nochmal={() => setVersuch((v) => v + 1)}
    >
      {(antwort) => <Inhalt a={antwort} setze={setze} />}
    </Seitenrahmen>
  )
}
