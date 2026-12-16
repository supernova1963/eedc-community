// Seite «Wärmepumpe»: Flächen nach der Antwort der Route `waermepumpe` (backend/api/dz_waermepumpe.py), Aufbau nach dem
// Mockup. Filter: Zeitraum und Bauart (`w`; die Namen der Bauarten kommen aus der Antwort). Die Arbeitszahl bildet allein
// der Server (core/wp_jaz.py); die Seite zeigt keine «Wärme je kWh Strom» aus Summen, keinen höchsten Wert (§2 Regel 6),
// rechnet und zählt nichts. Texte sind Entwürfe (Bau-Konzept §2 Regel 10).
import { useState } from 'react'

import { useRoute } from '../api'
import { Rangbalken, type RangZeile } from '../diagramme/Balken'
import { Zahlkachel } from '../diagramme/Kachel'
import { Linie } from '../diagramme/Linie'
import { anlagen, energie, mitEinheit, zahl } from '../format'
import { regionsname } from '../regionen'
import { Filterzeile } from '../teile/Filterzeile'
import { Flaeche } from '../teile/Flaeche'
import { LageKachel, MedianZeile, OhneWertJeAnlage, jahresgangPunkte, jahresgangReihen, jeAnlage, jeMonat } from '../teile/Lagezeilen'
import { Seitenrahmen } from '../teile/Seitenrahmen'
import { zeitraumText } from '../teile/Zeitraum'
import type { WaermepumpeAntwort, Wert } from '../typen'
import { EIGENE_FILTER, useFilter, type FilterWechsel } from '../useFilter'
import { WertAnzahl, WertN, WertText, WertZahl, durchschnitt, gezaehlteMonate, mindestensAnlagen, ohneAnlage, zahlOderLuecke } from '../wert'

const az = (x: number) => zahl(x, 2)
const kwh = (x: number) => zahl(x)
const PASSIV = 'Passiv gekühlte Anlagen tragen keine Arbeitszahl; ihr Strom und ihre Wärme zählen in den Mengen.'

function Kennzahlen({ a }: { a: WaermepumpeAntwort }) {
  const k = a.kennzahlen
  const zr = a.filter.zeitraum
  const anteil = k.anteil.status !== 'unter_mindestgruppe' ? k.anteil : null
  const gm = gezaehlteMonate(k.waerme_kwh.summe)
  return (
    <div className="g g6">
      <Zahlkachel titel="Anlagen mit Wärmepumpe" fuss={anteil ? `${zahl(anteil.n)} von ${anlagen(anteil.von ?? 0)}` : undefined}>
        <WertZahl w={k.anteil} format={(x) => <>{zahl(x, 1)}<small>%</small></>} />
      </Zahlkachel>
      <LageKachel titel={`Arbeitszahl ${zeitraumText(zr)}, Median`} g={k.arbeitszahl} format={az} />
      <LageKachel titel="Arbeitszahl im Vorjahr" g={k.arbeitszahl} vorjahr format={az} />
      <LageKachel titel={`${jeMonat(zr, 'Strom je Anlage')} ${zeitraumText(zr)}`} g={k.strom_kwh.lage} format={kwh} einheit="kWh" />
      <LageKachel titel={`${jeMonat(zr, 'Wärme je Anlage')} ${zeitraumText(zr)}`} g={k.waerme_kwh.lage} format={kwh} einheit="kWh" />
      <Zahlkachel titel={gm && zr.art !== 'monat' ? 'Wärme zusammen, gezeigte Monate' : `Wärme zusammen ${zeitraumText(zr)}`}
        fuss={<><WertAnzahl w={k.waerme_kwh.summe} />
          {gm && gm.monate !== zr.monate ? <> · {zahl(gm.monate)} von {zahl(zr.monate)} Monaten</> : null}
          <br />Strom <WertText w={k.strom_kwh.summe} format={energie} /></>}>
        <WertZahl w={k.waerme_kwh.summe} format={energie} />
      </Zahlkachel>
    </div>
  )
}

function NachBauart({ a, zu12 }: { a: WaermepumpeAntwort; zu12: () => void }) {
  const nb = a.nach_bauart
  const zr = a.filter.zeitraum
  const ohne = nb.bauarten.every((b) => b.arbeitszahl === null)
  return (
    <Flaeche titel="Arbeitszahl nach Bauart" unter={jeAnlage(zr, `Arbeitszahl ${zeitraumText(zr)}`)}>
      {ohne ? <OhneWertJeAnlage zu12={zu12} /> : null}
      <div className="tbx">
        <table className="tb">
          <thead>
            <tr><th>Bauart</th><th className="num">Anlagen</th><th className="num">Arbeitszahl</th><th className="num">mit Wert</th></tr>
          </thead>
          <tbody>
            {nb.bauarten.map((b) => (
              <tr key={b.w} className={b.w === nb.markiert ? 'hervor' : undefined}>
                <td>{b.name}</td>
                <td className="num"><WertZahl w={b.anlagen} format={(x) => zahl(x)} /></td>
                <td className="num">
                  {b.arbeitszahl ? (
                    <>
                      <WertZahl w={b.arbeitszahl} format={az} />
                      {zahlOderLuecke(durchschnitt(b.arbeitszahl)) !== null
                        ? <small className="tb-zus">Durchschnitt <WertZahl w={durchschnitt(b.arbeitszahl)} format={az} /></small> : null}
                    </>
                  ) : '—'}
                </td>
                <td className="num dim"><WertN w={b.arbeitszahl} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="fn">{PASSIV} Wählbar sind Bauarten mit {mindestensAnlagen(a.kopf.mindestgruppe)}.</p>
    </Flaeche>
  )
}

function NachRegion({ a, zu12 }: { a: WaermepumpeAntwort; zu12: () => void }) {
  const nr = a.nach_region
  const zr = a.filter.zeitraum
  const nachWert = (x: Wert) => zahlOderLuecke(x) ?? -1
  const zeilen: RangZeile[] = nr ? [...nr.regionen]
    .sort((x, y) => nachWert(y) - nachWert(x))
    .map((z) => ({ schluessel: z.region, name: regionsname(z.region), w: z })) : []
  if (nr?.uebrige) zeilen.push({ schluessel: 'uebrige', name: 'übrige', w: nr.uebrige, gedaempft: true })
  return (
    <Flaeche titel="Arbeitszahl nach Region" unter={jeAnlage(zr, `Arbeitszahl ${zeitraumText(zr)}`)}>
      {nr === null ? <OhneWertJeAnlage zu12={zu12} /> : (
        <>
          <Rangbalken zeilen={zeilen} format={az} formatLang={(x) => `Arbeitszahl ${az(x)}`} einheit="Zahl"
            beschreibung="Arbeitszahl nach Region" />
          {nr.uebrige ? (
            <p className="fn">
              Regionen {ohneAnlage(a.kopf.mindestgruppe)} mit Wert stehen in «übrige», hier {zahl(nr.uebrige.regionen)} Regionen.
            </p>
          ) : null}
        </>
      )}
    </Flaeche>
  )
}

function Zeitraumtafel({ a, zu12 }: { a: WaermepumpeAntwort; zu12: () => void }) {
  const k = a.kennzahlen
  const zr = a.filter.zeitraum
  return (
    <Flaeche titel={`Je Anlage ${zeitraumText(zr)}`} unter={jeAnlage(zr, 'Arbeitszahl, Strom und Wärme')}>
      {k.arbeitszahl === null ? <OhneWertJeAnlage zu12={zu12} /> : (
        <div>
          <MedianZeile name="Arbeitszahl" w={k.arbeitszahl.zeitraum} format={az} />
          <MedianZeile name={jeMonat(zr, 'Strom')} w={k.strom_kwh.lage?.zeitraum ?? null} format={(x) => mitEinheit(x, 'kWh')} />
          <MedianZeile name={jeMonat(zr, 'Wärme')} w={k.waerme_kwh.lage?.zeitraum ?? null} format={(x) => mitEinheit(x, 'kWh')} />
        </div>
      )}
    </Flaeche>
  )
}

function ArbeitszahlJeMonat({ a }: { a: WaermepumpeAntwort }) {
  const jg = a.arbeitszahl_je_monat
  if (!jg) return null
  return (
    <Flaeche klasse="p w2" titel="Arbeitszahl im Jahresgang" unter={`Median und mittlere Hälfte der Anlagen je Monat, ${jg.jahr}; ${jg.vorjahr} als Linie`}>
      <div className="leg">
        <span><i className="key" />{jg.jahr}, Median</span>
        <span><i className="sw band akt" />mittlere Hälfte der Anlagen</span>
        <span><i className="key mute" />{jg.vorjahr}</span>
      </div>
      <Linie punkte={jahresgangPunkte(jg)} reihen={jahresgangReihen(jg)} band="akt" format={az}
        beschreibung={`Arbeitszahl je Monat, ${jg.jahr} gegen ${jg.vorjahr}`} />
      <p className="fn">
        Ob eine Arbeitszahl gebildet werden darf, entscheidet eedc je Monat; Monate mit gemischter Abgrenzung zählen in den
        Mengen mit, aber nicht in dieser Kurve. {PASSIV} Die mittlere Hälfte zeigt die Seite ab {a.kopf.quartile_ab} Anlagen.
      </p>
    </Flaeche>
  )
}

function StromJeMonat({ a }: { a: WaermepumpeAntwort }) {
  const jg = a.strom_je_monat
  if (!jg) return null
  return (
    <Flaeche klasse="p w1" titel="Strom je Monat" unter={`Median der Anlagen mit Wärmepumpe, kWh, ${jg.jahr} gegen ${jg.vorjahr}`}>
      <Linie punkte={jahresgangPunkte(jg)} reihen={jahresgangReihen(jg)} format={(x) => mitEinheit(x, 'kWh')}
        beschreibung={`Strom der Wärmepumpe je Monat, ${jg.jahr} gegen ${jg.vorjahr}`} />
      <p className="fn">Ein Monat {ohneAnlage(a.kopf.mindestgruppe)} bleibt eine Lücke in der Linie.</p>
    </Flaeche>
  )
}

function Inhalt({ a, setze }: { a: WaermepumpeAntwort; setze: (w: FilterWechsel) => void }) {
  const zu12 = () => setze({ z: '12m' })
  return (
    <>
      <Kennzahlen a={a} />
      <div className="g g3">
        <NachBauart a={a} zu12={zu12} />
        <NachRegion a={a} zu12={zu12} />
        <Zeitraumtafel a={a} zu12={zu12} />
      </div>
      <div className="row">
        <ArbeitszahlJeMonat a={a} />
        <StromJeMonat a={a} />
      </div>
    </>
  )
}

export function Waermepumpe() {
  const { filter, setze, zuruecksetzen, anlageInAdresse } = useFilter()
  const [versuch, setVersuch] = useState(0)
  const zustand = useRoute<WaermepumpeAntwort>('waermepumpe', filter, EIGENE_FILTER.waermepumpe, versuch)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  const bauart = a?.filter.optionen.bauarten.find((b) => b.w === a.filter.w) ?? null
  return (
    <Seitenrahmen
      titel="Wärmepumpe"
      gruppe={bauart ? bauart.name : null}
      gruppenname={null}
      lead="Wie viel Wärme aus einer Kilowattstunde Strom wird: nach Bauart, Region und Monat. Gemessen in bewohnten Häusern, nicht auf dem Prüfstand."
      filterzeile={<Filterzeile antwort={a} filter={filter} setze={setze} eigene={EIGENE_FILTER.waermepumpe} />}
      zustand={zustand}
      anlageInAdresse={anlageInAdresse}
      zuruecksetzen={() => zuruecksetzen(EIGENE_FILTER.waermepumpe)}
      nochmal={() => setVersuch((v) => v + 1)}
    >
      {(antwort) => <Inhalt a={antwort} setze={setze} />}
    </Seitenrahmen>
  )
}
