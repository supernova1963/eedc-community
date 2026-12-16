// Seite «Lage»: Flächen nach der Antwort der Route `lage` (backend/api/dz.py), Anordnung nach dem Mockup. Die Seite
// zeigt, formatiert und setzt Balken; sie bildet keine Summe, keine Differenz, keinen Anteil, keinen Median und keinen
// Durchschnitt aus Werten der Antwort. Was die Antwort nicht trägt, erscheint nicht (kein «Höchster Wert einer Anlage»,
// §2 Regel 6).
import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'

import { useRoute } from '../api'
import { Messbalken, Rangbalken, Spanne, type RangZeile } from '../diagramme/Balken'
import { Kennzeile, Zahlkachel } from '../diagramme/Kachel'
import { Kachelkarte, type KartenWert } from '../diagramme/Kachelkarte'
import { Linie, type LinienPunkt } from '../diagramme/Linie'
import { anlagen, energie, mitEinheit, monatAllein, monatKurz, monatsKuerzel, monatsname, prozent, zahl } from '../format'
import { regionsname } from '../regionen'
import { Filterzeile } from '../teile/Filterzeile'
import { Flaeche } from '../teile/Flaeche'
import { Quellenzeile, ReiheHinweis } from '../teile/Reihe'
import { jeMonat } from '../teile/Lagezeilen'
import { Seitenrahmen } from '../teile/Seitenrahmen'
import { zeitraumText } from '../teile/Zeitraum'
import type { Groesse, LageAntwort, Summen, Wert, Zeitraum } from '../typen'
import { EIGENE_FILTER, useFilter } from '../useFilter'
import {
  GEMEINSAME_REIHEN, WertAnzahl, WertText, WertZahl, durchschnitt, gezaehlteMonate, ohneAnlage, ohneDatenImZeitraum, vonAnlagen, wenigerAls, zahlOderLuecke,
} from '../wert'

/** Derselbe Zeitraum ein Jahr früher, als Beschriftung; das Vorjahr nennt der Server (`jahresgang.vorjahr`). */
function vorjahrText(zr: Zeitraum, vorjahr: number | null): string {
  if (zr.art === 'monat' && zr.von && vorjahr !== null) return `${monatAllein(zr.von)} ${vorjahr}`
  if (zr.art === 'jahr' && vorjahr !== null) return `${vorjahr}, dieselben Monate`
  return 'Die zwölf Monate davor'
}

/** Autarkie und Eigenverbrauch: der Wert des Zeitraums vor der Vorjahreszeile, auch wenn die Zeile umbricht; darunter
 *  der Durchschnitt als kleine Zeile, ebenso mit Vorjahr (bei «Gesamt» ohne). Über mehrere Monate bildet der Server
 *  beide aus den gesendeten kWh (Bau-Konzept §2 Regel 21). */
function Prozentzeile({ name, g, vorjahr }: { name: string; g: Groesse; vorjahr: string }) {
  return (
    <>
      <Kennzeile name={`${name}, Median`}
        danach={g.vorjahr !== null ? <>{vorjahr}: <WertText w={g.vorjahr} format={(x) => prozent(x)} /></> : null}>
        <WertText w={g.zeitraum} format={(x) => prozent(x)} />
      </Kennzeile>
      <Durchschnittzeile name={name} g={g} vorjahr={vorjahr} format={(x) => prozent(x)} />
    </>
  )
}

/** Der Durchschnitt (arithmetisches Mittel der Werte je Anlage) als kleine Zeile unter dem Median, mit Vorjahr. */
function Durchschnittzeile({ name, g, vorjahr, format }: { name: string; g: Groesse; vorjahr: string; format: (x: number) => string }) {
  return (
    <div className="stat klein">
      <span>{name}, Durchschnitt</span>
      <b><WertText w={durchschnitt(g.zeitraum)} format={format} mitAnzahl={false} /></b>
      {g.vorjahr !== null
        ? <small className="stat-zus stat-danach">{vorjahr}: <WertText w={durchschnitt(g.vorjahr)} format={format} mitAnzahl={false} /></small>
        : null}
    </div>
  )
}

function Ertrag({ a }: { a: LageAntwort }) {
  const zr = a.filter.zeitraum
  const g = a.monatszahl.ertrag_je_kwp
  const stellen = zr.art === 'monat' ? 1 : 0
  const gross = (x: number) => <>{zahl(x, stellen)}<small>kWh/kWp</small></>
  const kurz = (x: number) => zahl(x, stellen)
  const lang = (x: number) => mitEinheit(x, 'kWh/kWp', stellen)
  const vj = vorjahrText(zr, a.jahresgang?.vorjahr ?? null)
  const meldemonat = zr.bis
  const gemeldet = meldemonat ? a.anlagen_mit_daten.find((e) => e.monat === meldemonat) : undefined
  const vorlaeufig = meldemonat !== null && meldemonat === a.kopf.juengster_monat && a.kopf.vorlaeufig
  return (
    <Flaeche
      klasse="p w1"
      titel={`${jeMonat(zr, 'Ertrag je kWp')} ${zeitraumText(zr)}`}
      unter={zr.art === 'monat' ? 'Median der Anlagen, kWh je kWp installierter Leistung' : 'Median der Anlagen, kWh je kWp und Monat'}
    >
      {g === null ? (
        <div>
          <p className="big">Für diesen Zeitraum gibt es noch keine Monatswerte.</p>
        </div>
      ) : (
        <>
          <div className="hero"><WertZahl w={g.zeitraum} format={gross} /></div>
          <Spanne w={g.zeitraum} format={lang} beschreibung="Ertrag je kWp" quartileAb={a.kopf.quartile_ab} />
          <div>
            {g.vorjahr !== null ? <Kennzeile name={`${vj}, Median`}><WertText w={g.vorjahr} format={kurz} /></Kennzeile> : null}
            <Durchschnittzeile name="Ertrag je kWp" g={g} vorjahr={vj} format={kurz} />
            {a.monatszahl.autarkie_prozent ? <Prozentzeile name="Autarkie" g={a.monatszahl.autarkie_prozent} vorjahr={vj} /> : null}
            {a.monatszahl.eigenverbrauch_prozent ? (
              <Prozentzeile name="Eigenverbrauch" g={a.monatszahl.eigenverbrauch_prozent} vorjahr={vj} />
            ) : null}
          </div>
        </>
      )}
      {meldemonat ? (
        <Messbalken
          titel={`Meldestand ${monatsname(meldemonat)}`}
          zusatz={vorlaeufig ? <span className="vorl">, vorläufig</span> : null}
          w={gemeldet}
          von={zahlOderLuecke(a.filter.anlagen)}
          monat={monatsname(meldemonat)}
        />
      ) : null}
    </Flaeche>
  )
}

/** Kopf einer Summen-Kachel: «Erzeugt im November 2026» oder, über mehrere Monate, «Erzeugt seit August 2020». */
function zeitTitel(name: string, w: Wert, zr: Zeitraum): string {
  const gm = gezaehlteMonate(w)
  if (zr.art === 'monat' && zr.von) return `${name} im ${monatsname(zr.von)}`
  return gm ? `${name} seit ${monatsname(gm.erster)}` : `${name} ${zeitraumText(zr)}`
}

function MonateZaehlen({ w, zr }: { w: Wert; zr: Zeitraum }) {
  const gm = gezaehlteMonate(w)
  if (!gm || gm.monate === zr.monate) return null
  return <> · {zahl(gm.monate)} von {zahl(zr.monate)} Monaten</>
}

function SummenKacheln({ s, zr }: { s: Summen; zr: Zeitraum }) {
  return (
    <div className="w2 g g6 summen">
      <Zahlkachel titel="Anlagen"><WertZahl w={s.anlagen} format={(x) => zahl(x)} /></Zahlkachel>
      <Zahlkachel titel="Installierte Leistung" fuss={<WertAnzahl w={s.kwp} />}>
        <WertZahl w={s.kwp} format={(x) => <>{zahl(x, 1)}<small>kWp</small></>} />
      </Zahlkachel>
      <SpeicherKachel s={s} />
      <Zahlkachel titel={zeitTitel('Erzeugt', s.erzeugt_kwh, zr)}
        fuss={<><WertAnzahl w={s.erzeugt_kwh} /><MonateZaehlen w={s.erzeugt_kwh} zr={zr} /><br />selbst verbraucht <WertText w={s.selbst_verbraucht_kwh} format={energie} /></>}>
        <WertZahl w={s.erzeugt_kwh} format={energie} />
      </Zahlkachel>
      <Zahlkachel titel={zeitTitel('Wärme aus Wärmepumpen', s.wp_waerme_kwh, zr)}
        fuss={<><WertAnzahl w={s.wp_waerme_kwh} /><MonateZaehlen w={s.wp_waerme_kwh} zr={zr} /><br />Strom <WertText w={s.wp_strom_kwh} format={energie} /></>}>
        <WertZahl w={s.wp_waerme_kwh} format={energie} />
      </Zahlkachel>
      <Zahlkachel titel={zeitTitel('Elektrisch gefahren', s.eauto_km, zr)}
        fuss={<><WertAnzahl w={s.eauto_km} /><MonateZaehlen w={s.eauto_km} zr={zr} /></>}>
        <WertZahl w={s.eauto_km} format={(x) => <>{zahl(x)}<small>km</small></>} />
      </Zahlkachel>
    </div>
  )
}

/** Speicher: Summe mit Median daneben. Steht die Gruppe in der Reihe der Speicher-Summe im Rest (§2 Regel 5), trägt
 *  die Summe «übrige» und der Median seine eigene Anlagenzahl. Trägt die Summe keinen Wert, hat die Kachel keinen Fuß. */
function SpeicherKachel({ s }: { s: Summen }) {
  const kwh = (x: number) => <>{zahl(x, 1)}<small>kWh</small></>
  return (
    <Zahlkachel titel="Speicher"
      fuss={zahlOderLuecke(s.speicher_kwh) === null ? undefined : <><WertAnzahl w={s.speicher_kwh} />, Median {s.speicher_kwh.status === 'uebrige'
        ? <WertText w={s.speicher_kwh_median} format={(x) => mitEinheit(x, 'kWh', 1)} />
        : <WertZahl w={s.speicher_kwh_median} format={(x) => mitEinheit(x, 'kWh', 1)} />}</>}>
      <WertZahl w={s.speicher_kwh} format={kwh} />
    </Zahlkachel>
  )
}

function monatsZahl(monat: string): number {
  return Number(monat.slice(5, 7))
}

function Jahresgang({ a }: { a: LageAntwort }) {
  const m = a.kopf.mindestgruppe
  const jg = a.jahresgang
  if (!jg) return null
  const punkte: LinienPunkt[] = Array.from({ length: 12 }, (_, i) => {
    const nr = i + 1
    return {
      x: monatsKuerzel(nr),
      titel: monatsKuerzel(nr),
      werte: {
        akt: jg.monate.find((e) => monatsZahl(e.monat) === nr),
        vor: jg.vorjahr_monate.find((e) => monatsZahl(e.monat) === nr),
      },
    }
  })
  const erster = jg.monate[0]?.monat
  const letzter = jg.monate[jg.monate.length - 1]?.monat
  const aktName = erster && letzter && jg.monate.length < 12 ? `${jg.jahr}, ${monatAllein(erster)} bis ${monatAllein(letzter)}` : `${jg.jahr}`
  return (
    <Flaeche klasse="p w2" titel="Jahresgang" unter="Median des Ertrags je kWp und Monat">
      <div className="leg">
        <span><i className="key" />{aktName}</span>
        <span><i className="key mute" />{jg.vorjahr}</span>
      </div>
      <Linie
        punkte={punkte}
        reihen={[{ schluessel: 'akt', name: String(jg.jahr), farbe: 'akt' }, { schluessel: 'vor', name: String(jg.vorjahr), farbe: 'mute' }]}
        format={(x) => mitEinheit(x, 'kWh/kWp', 1)}
        beschreibung={`Ertrag je kWp und Monat, ${jg.jahr} gegen ${jg.vorjahr}`}
      />
      <p className="fn">Ein Monat {ohneAnlage(m)} bleibt eine Lücke in der Linie.</p>
    </Flaeche>
  )
}

function JahresertragNachRegion({ a, r }: { a: LageAntwort; r: string | null }) {
  const j = a.jahresertrag_nach_region
  const nachWert = (x: Wert) => zahlOderLuecke(x) ?? -1
  const zeilen: RangZeile[] = [...j.regionen]
    .sort((x, y) => nachWert(y) - nachWert(x))
    .map((z) => ({ schluessel: z.region, name: regionsname(z.region), w: z, hervor: z.region === r }))
  if (j.uebrige) zeilen.push({ schluessel: 'uebrige', name: 'übrige', w: j.uebrige, gedaempft: true, hervor: r === 'uebrige' })
  return (
    <Flaeche klasse="p w1" id="jahresertrag" titel="Jahresertrag nach Region" unter="Median, kWh je kWp und Jahr">
      <Rangbalken zeilen={zeilen} format={(x) => zahl(x)} formatLang={(x) => mitEinheit(x, 'kWh/kWp')} einheit="kWh/kWp"
        beschreibung="Jahresertrag je kWp nach Region" />
      <p className="fn">
        {j.uebrige ? `«übrige» fasst ${zahl(j.uebrige.regionen)} Regionen zusammen, die einzeln nicht gezeigt werden. ` : ''}
        Die gewählte Größe wirkt auf diese Fläche, die Region nicht.
      </p>
    </Flaeche>
  )
}

function AnlagenMitDaten({ a }: { a: LageAntwort }) {
  const reihe = a.anlagen_mit_daten
  if (!reihe.length) return null
  const punkte: LinienPunkt[] = reihe.map((e) => ({ x: monatKurz(e.monat), titel: monatsname(e.monat), werte: { n: e } }))
  const ticks = reihe.filter((e) => e.monat.endsWith('-01')).map((e) => monatKurz(e.monat))
  return (
    <Flaeche klasse="p w2" titel="Anlagen mit Daten" unter="Zahl der Anlagen, für die der jeweilige Monat vorliegt">
      <Linie
        punkte={punkte}
        reihen={[{ schluessel: 'n', name: 'Anlagen mit Daten', farbe: 'akt' }]}
        format={(x) => anlagen(x)}
        mitAnzahl={false}
        hoehe={170}
        ticks={ticks}
        tickFormat={(x) => x.slice(-4)}
        beschreibung={`Anlagen mit Daten je Monat, ${monatsname(reihe[0].monat)} bis ${monatsname(reihe[reihe.length - 1].monat)}`}
      />
      <p className="fn">Monate {ohneAnlage(a.kopf.mindestgruppe)} bleiben eine Lücke.</p>
    </Flaeche>
  )
}

/** Schritt A6: Sonnenschein je Land über die Monate des Zeitraums als Kachelkarte; die Antwort nennt jede Region mit
 *  Reihe (auch ohne Anlage) — ein Kürzel, das fehlt, hat keine Reihe. Darunter Deutschland und die gezählten Monate. */
function Sonnenschein({ a, r }: { a: LageAntwort; r: string | null }) {
  const s = a.sonnenschein
  const zr = a.filter.zeitraum
  const im = zeitraumText(zr)
  const werte = new Map<string, KartenWert | null>(s.regionen.map((z) => [z.region, z.sonnenschein]))
  const ohne = r !== null && r !== 'uebrige' && !werte.has(r) ? r : null
  const d = s.deutschland
  const ok = a.quelle.status === 'ok'
  return (
    <Flaeche klasse="p w1 sonne-lage" titel={`Sonnenschein ${im}`} unter="Prozent des Mittels 1991–2020 je Land, Deutscher Wetterdienst; im Titel jeder Kachel auch die Stunden">
      <ReiheHinweis quelle={a.quelle} ohneReihe={ok ? ohne : null} />
      {ok ? (
        <div className="sonne-lage-inhalt">
          <Kachelkarte werte={werte} markiert={r} zeitraum={im} beschreibung={`Kachelkarte der Länder mit Sonnenscheindauer ${im}`} />
          <div className="sonne-lage-text">
            <Kennzeile name="Deutschland"
              danach={d ? <>{d.monate_gezaehlt === 1 ? monatsname(d.von) : `${monatsname(d.von)} bis ${monatsname(d.bis)}, ${zahl(d.monate_gezaehlt)} Monate mit Wert der Reihe`}</> : undefined}>
              {d ? `${zahl(d.stunden, 1)} Stunden · ${zahl(d.prozent)} % des Mittels` : <span className="unter">kein Wert der Reihe</span>}
            </Kennzeile>
            <p className="fn">{GEMEINSAME_REIHEN}</p>
            <Quellenzeile quelle={a.quelle} abgeleitet="Prozent" />
          </div>
        </div>
      ) : null}
    </Flaeche>
  )
}

const AUSSTATTUNG: [keyof LageAntwort['ausstattung'], string][] = [
  ['speicher', 'Speicher'], ['wallbox', 'Wallbox'], ['waermepumpe', 'Wärmepumpe'], ['eauto', 'E-Auto'], ['balkonkraftwerk', 'Balkonkraftwerk'],
]

function Ausstattung({ a }: { a: LageAntwort }) {
  const von = vonAnlagen(Object.values(a.ausstattung))
  const nachWert = (x: Wert) => zahlOderLuecke(x) ?? -1
  const zeilen: RangZeile[] = AUSSTATTUNG.map(([k, name]) => ({ schluessel: k, name, w: a.ausstattung[k] }))
    .sort((x, y) => nachWert(y.w) - nachWert(x.w))
  return (
    <Flaeche klasse="p w1" titel="Ausstattung" unter={von !== null ? `Anteil der ${anlagen(von)}` : 'Anteil der Anlagen'}>
      <Rangbalken zeilen={zeilen} format={(x) => zahl(x, 1)} formatLang={(x) => prozent(x)} einheit="%" achse={100}
        beschreibung="Anteil der Anlagen mit Speicher, Wallbox, Wärmepumpe, E-Auto und Balkonkraftwerk" />
      <p className="fn">eedc-Anwender sind überdurchschnittlich ausgestattet. Die Zahlen beschreiben diese Community, nicht den deutschen Durchschnitt.</p>
    </Flaeche>
  )
}

/** Eine Lage im Zeitraum der Kurzkarte: Median mit Anlagenzahl, Durchschnitt als kleiner Zusatz; ohne Monate `null`. */
function KurzZeile({ name, w, format }: { name: string; w: Wert | null; format: (x: number) => string }) {
  if (w === null) return <Kennzeile name={name}><span className="unter">keine Monatswerte</span></Kennzeile>
  const d = durchschnitt(w)
  return (
    <Kennzeile name={`${name}, Median`} danach={zahlOderLuecke(d) !== null ? <>Durchschnitt <WertText w={d} format={format} mitAnzahl={false} /></> : undefined}>
      <WertText w={w} format={format} />
    </Kennzeile>
  )
}

/** Unterzeile einer Kurzkarte: «80 von 100 Anlagen» aus der Form der Ausstattung — oder «keine Anlage» bzw. «weniger als 3
 *  Anlagen» (`wert.tsx`). */
function vonSatz(w: Wert, mindestgruppe: number): string {
  return w.status !== 'unter_mindestgruppe' ? `${zahl(w.n)} von ${anlagen(w.von ?? 0)}` : wenigerAls(mindestgruppe)
}

/** Die drei Kurzkarten (Schritt A4): dieselben Werte wie die Seiten, für die Auswahl dieser Seite. Jede Karte verlinkt auf
 *  ihre Seite; die Adresse (Zeitraum, Region, Größe) geht mit. */
function Kurzkarten({ a }: { a: LageAntwort }) {
  const { search } = useLocation()
  const k = a.kurzkarten
  const zr = a.filter.zeitraum
  const m = a.kopf.mindestgruppe
  const im = `Werte je Anlage ${zeitraumText(zr)}`
  return (
    <div className="g g3 kurzkarten">
      <Flaeche klasse="p kurz" titel="Speicher" unter={<>Anlagen mit Speicher: {vonSatz(k.speicher.anteil, m)}<br />{im}</>}>
        <div>
          <KurzZeile name="Kapazität" w={k.speicher.kapazitaet_kwh} format={(x) => mitEinheit(x, 'kWh', 1)} />
          <KurzZeile name="Wirkungsgrad" w={k.speicher.wirkungsgrad} format={(x) => prozent(x)} />
        </div>
        <Link className="more" to={{ pathname: '/speicher', search }}>Zum Thema Speicher →</Link>
      </Flaeche>
      <Flaeche klasse="p kurz" titel="Wärmepumpe" unter={<>Anlagen mit Wärmepumpe: {vonSatz(k.waermepumpe.anteil, m)}<br />{im}</>}>
        <div>
          <KurzZeile name="Arbeitszahl" w={k.waermepumpe.arbeitszahl} format={(x) => zahl(x, 2)} />
          <KurzZeile name={jeMonat(zr, 'Strom')} w={k.waermepumpe.strom_kwh} format={(x) => mitEinheit(x, 'kWh')} />
        </div>
        <Link className="more" to={{ pathname: '/waermepumpe', search }}>Zum Thema Wärmepumpe →</Link>
      </Flaeche>
      <Flaeche klasse="p kurz" titel="E-Mobilität"
        unter={<>Anlagen mit E-Auto: {vonSatz(k.emobilitaet.anteil_eauto, m)} · mit Wallbox: {vonSatz(k.emobilitaet.anteil_wallbox, m)}<br />{im}</>}>
        <div>
          <KurzZeile name={jeMonat(zr, 'Ladung an der Wallbox')} w={k.emobilitaet.ladung_wallbox_kwh} format={(x) => mitEinheit(x, 'kWh')} />
          <KurzZeile name="Davon aus PV" w={k.emobilitaet.pv_anteil_wallbox} format={(x) => prozent(x)} />
          <KurzZeile name="Verbrauch je 100 km" w={k.emobilitaet.verbrauch_je_100km} format={(x) => mitEinheit(x, 'kWh', 1)} />
        </div>
        <Link className="more" to={{ pathname: '/e-mobilitaet', search }}>Zum Thema E-Mobilität →</Link>
      </Flaeche>
    </div>
  )
}

/** Die Auswahl hat Anlagen (`filter.anlagen` trägt einen Wert), der Ertrag je kWp im Zeitraum aber keinen: ein Hinweis
 *  über den Flächen. Nur nach dem Status der zwei Werte der Antwort; ohne Monate trägt die Antwort keine Monatszahl. */
function OhneDaten({ a }: { a: LageAntwort }) {
  const ertrag = a.monatszahl.ertrag_je_kwp
  if (zahlOderLuecke(a.filter.anlagen) === null || ertrag === null || zahlOderLuecke(ertrag.zeitraum) !== null) return null
  return (
    <div className="note leer-auswahl ohne-daten" role="status">
      <span>{ohneDatenImZeitraum(a.kopf.mindestgruppe, zeitraumText(a.filter.zeitraum))}</span>
    </div>
  )
}

function Inhalt({ a, r }: { a: LageAntwort; r: string | null }) {
  return (
    <>
      <OhneDaten a={a} />
      <div className="row">
        <Ertrag a={a} />
        <SummenKacheln s={a.summen} zr={a.filter.zeitraum} />
      </div>
      <div className="row">
        <Jahresgang a={a} />
        <JahresertragNachRegion a={a} r={r} />
      </div>
      <div className="row">
        <Sonnenschein a={a} r={r} />
      </div>
      <Kurzkarten a={a} />
      <div className="row">
        <AnlagenMitDaten a={a} />
        <Ausstattung a={a} />
      </div>
    </>
  )
}

function gruppenTitel(a: LageAntwort): string | null {
  const teile: string[] = []
  if (a.filter.r) teile.push(regionsname(a.filter.r))
  const klasse = a.filter.optionen.groessen.find((k) => k.g === a.filter.g)
  if (klasse) teile.push(klasse.name)
  return teile.length ? teile.join(' · ') : null
}

export function Lage() {
  const { filter, setze, zuruecksetzen, anlageInAdresse } = useFilter()
  const [versuch, setVersuch] = useState(0)
  const zustand = useRoute<LageAntwort>('lage', filter, EIGENE_FILTER.lage, versuch)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  const gruppenname = a?.filter.optionen.groessen.find((k) => k.g === a.filter.g && k.status === 'zusammengelegt')?.name ?? null
  return (
    <Seitenrahmen
      titel="Lage der Community"
      gruppe={a ? gruppenTitel(a) : null}
      gruppenname={gruppenname}
      lead={<>
        Was {a && zahlOderLuecke(a.kopf.anlagen) !== null ? anlagen(zahlOderLuecke(a.kopf.anlagen)!) : 'die Anlagen'} in Deutschland, Österreich und der Schweiz erzeugen, speichern,
        verheizen und verfahren. Ohne Namen und Adresse, gemessen mit eedc, gezeigt als Summen und Verteilungen.
      </>}
      filterzeile={<Filterzeile antwort={a} filter={filter} setze={setze} eigene={EIGENE_FILTER.lage} />}
      zustand={zustand}
      anlageInAdresse={anlageInAdresse}
      zuruecksetzen={() => zuruecksetzen(EIGENE_FILTER.lage)}
      nochmal={() => setVersuch((v) => v + 1)}
    >
      {(antwort) => <Inhalt a={antwort} r={filter.r} />}
    </Seitenrahmen>
  )
}
