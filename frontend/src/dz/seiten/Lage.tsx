// Seite «Lage»: Flächen nach der Antwort der Route `lage` (backend/api/dz.py), Anordnung nach dem Mockup. Die Seite
// zeigt, formatiert und setzt Balken; sie bildet keine Summe, keine Differenz, keinen Anteil und keinen Median aus
// Werten der Antwort. Was die Antwort nicht trägt, erscheint nicht (kein «Höchster Wert einer Anlage», §2 Regel 6).
import { useState, type ReactNode } from 'react'

import { useRoute } from '../api'
import { Messbalken, Rangbalken, Spanne, type RangZeile } from '../diagramme/Balken'
import { Kennzeile, Zahlkachel } from '../diagramme/Kachel'
import { Linie, type LinienPunkt } from '../diagramme/Linie'
import { anlagen, energie, mitEinheit, monatAllein, monatKurz, monatsKuerzel, monatsname, prozent, zahl } from '../format'
import { regionsname } from '../regionen'
import { Filterzeile } from '../teile/Filterzeile'
import { Fuss } from '../teile/Fuss'
import { Statusleiste } from '../teile/Statusleiste'
import type { FilterAntwort, Groesse, LageAntwort, Summen, Wert } from '../typen'
import { useFilter } from '../useFilter'
import {
  GruppennameKontext, MindestgruppeKontext, WertAnzahl, WertText, WertZahl, gezaehlteMonate, vonAnlagen, zahlOderLuecke,
} from '../wert'

type Zeitraum = FilterAntwort['zeitraum']

function zeitraumText(zr: Zeitraum): string {
  if (zr.art === 'monat' && zr.von) return `im ${monatsname(zr.von)}`
  if (zr.art === '12m' && zr.von && zr.bis) return `in 12 Monaten, ${monatsname(zr.von)} bis ${monatsname(zr.bis)}`
  if (zr.art === 'jahr' && zr.von && zr.bis) return `im Jahr ${zr.wert}, ${monatAllein(zr.von)} bis ${monatAllein(zr.bis)}`
  return 'über die ganze Zeit'
}

/** Derselbe Zeitraum ein Jahr früher, als Beschriftung; das Vorjahr nennt der Server (`jahresgang.vorjahr`). */
function vorjahrText(zr: Zeitraum, vorjahr: number | null): string {
  if (zr.art === 'monat' && zr.von && vorjahr !== null) return `${monatAllein(zr.von)} ${vorjahr}`
  if (zr.art === 'jahr' && vorjahr !== null) return `${vorjahr}, dieselben Monate`
  return 'Die zwölf Monate davor'
}

function Flaeche({ titel, unter, klasse = 'p', id, children }: { titel: ReactNode; unter?: ReactNode; klasse?: string; id?: string; children: ReactNode }) {
  return (
    <section className={klasse} id={id}>
      <div className="ph">
        <div>
          <h2 className="pt">{titel}</h2>
          {unter ? <p className="ps">{unter}</p> : null}
        </div>
      </div>
      {children}
    </section>
  )
}

/** Autarkie und Eigenverbrauch: der Wert des Zeitraums vor der Vorjahreszeile, auch wenn die Zeile umbricht. */
function Prozentzeile({ name, g, vorjahr }: { name: string; g: Groesse; vorjahr: string }) {
  return (
    <Kennzeile name={`${name}, Median`} danach={<>{vorjahr}: <WertText w={g.vorjahr} format={(x) => prozent(x)} /></>}>
      <WertText w={g.zeitraum} format={(x) => prozent(x)} />
    </Kennzeile>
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
      titel={`Ertrag je kWp ${zeitraumText(zr)}`}
      unter={zr.art === 'monat' ? 'Median der Anlagen, kWh je kWp installierter Leistung' : 'Median der Anlagen mit jedem Monat des Zeitraums, kWh je kWp'}
    >
      {g === null ? (
        <div>
          <p className="big">Über die ganze Zeit zeigt die Seite keinen Ertrag je kWp und Monat.</p>
          <button type="button" className="more linkknopf" onClick={() => document.getElementById('jahresertrag')?.scrollIntoView()}>
            Den Ertrag je kWp und Jahr zeigt «Jahresertrag nach Region» →
          </button>
        </div>
      ) : (
        <>
          <div className="hero"><WertZahl w={g.zeitraum} format={gross} /></div>
          <Spanne w={g.zeitraum} format={lang} beschreibung="Ertrag je kWp" quartileAb={a.kopf.quartile_ab} />
          <div>
            <Kennzeile name={`${vj}, Median`}><WertText w={g.vorjahr} format={kurz} /></Kennzeile>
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

/** Speicher: Summe mit Median daneben. Steht die Region in der Reihe der Speicher-Summe im Rest (§2 Regel 17), trägt
 *  die Summe «übrige» und der Median seine eigene Anlagenzahl; trägt die Antwort keine Summe, ist der Median die große Zahl. */
function SpeicherKachel({ s }: { s: Summen }) {
  const kwh = (x: number) => <>{zahl(x, 1)}<small>kWh</small></>
  if (zahlOderLuecke(s.speicher_kwh) === null && zahlOderLuecke(s.speicher_kwh_median) !== null) {
    return (
      <Zahlkachel titel="Speicher, Median" fuss={<WertAnzahl w={s.speicher_kwh_median} />}>
        <WertZahl w={s.speicher_kwh_median} format={kwh} />
      </Zahlkachel>
    )
  }
  return (
    <Zahlkachel titel="Speicher"
      fuss={<><WertAnzahl w={s.speicher_kwh} />, Median {s.speicher_kwh.status === 'uebrige'
        ? <WertText w={s.speicher_kwh_median} format={(x) => mitEinheit(x, 'kWh', 1)} />
        : <WertZahl w={s.speicher_kwh_median} format={(x) => mitEinheit(x, 'kWh', 1)} />}</>}>
      <WertZahl w={s.speicher_kwh} format={kwh} />
    </Zahlkachel>
  )
}

function OhneSummen() {
  return (
    <div className="p w2 ohne-summen">
      <p className="big">Summen gibt es für die ganze Community oder ein Bundesland.</p>
      <p className="fn">Mit gewählter Größe zeigt die Seite Mediane und Anlagenzahlen.</p>
    </div>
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
      <p className="fn">Ein Monat mit weniger als {m} Anlagen bleibt eine Lücke in der Linie.</p>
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
      <p className="fn">Monate mit weniger als {a.kopf.mindestgruppe} Anlagen bleiben eine Lücke.</p>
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

function Inhalt({ a, r }: { a: LageAntwort; r: string | null }) {
  return (
    <>
      <div className="row">
        <Ertrag a={a} />
        {a.summen ? <SummenKacheln s={a.summen} zr={a.filter.zeitraum} /> : <OhneSummen />}
      </div>
      <div className="row">
        <Jahresgang a={a} />
        <JahresertragNachRegion a={a} r={r} />
      </div>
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
  const zustand = useRoute<LageAntwort>('lage', filter, versuch)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  const gruppenname = a?.filter.optionen.groessen.find((k) => k.g === a.filter.g && k.status === 'zusammengelegt')?.name ?? null
  const gruppe = a ? gruppenTitel(a) : null
  return (
    <MindestgruppeKontext.Provider value={a?.kopf.mindestgruppe ?? null}>
      <GruppennameKontext.Provider value={gruppenname}>
        {a ? <Statusleiste kopf={a.kopf} /> : null}
        <main className="wrap" aria-busy={zustand.art === 'laedt'}>
          <div className="head">
            <div>
              <h1>Lage der Community{gruppe ? <span className="gruppe"> · {gruppe}</span> : null}</h1>
              <p className="lead">
                Was {a && zahlOderLuecke(a.kopf.anlagen) !== null ? anlagen(zahlOderLuecke(a.kopf.anlagen)!) : 'die Anlagen'} in Deutschland, Österreich und der Schweiz erzeugen, speichern,
                verheizen und verfahren. Anonym, gemessen mit eedc, gezeigt als Summen und Verteilungen.
              </p>
            </div>
            <Filterzeile antwort={a} filter={filter} setze={setze} />
          </div>
          {anlageInAdresse ? <p className="note hinweis-anlage">Die eigene Anlage zeigt eedc in der App.</p> : null}
          {zustand.art === 'unbekannter_filter' ? (
            <div className="note fehler" role="alert">
              <p>{zustand.satz}</p>
              <button type="button" className="btn" onClick={zuruecksetzen}>Filter zurücksetzen</button>
            </div>
          ) : null}
          {zustand.art === 'fehler' ? (
            <div className="note fehler" role="alert">
              <p>Die Zahlen konnten nicht geladen werden. {zustand.satz}</p>
              <button type="button" className="btn" onClick={() => setVersuch((v) => v + 1)}>Erneut versuchen</button>
            </div>
          ) : null}
          {zustand.art === 'laedt' && !a ? <p className="laedt" role="status">Die Zahlen werden geladen …</p> : null}
          {a ? <Inhalt a={a} r={filter.r} /> : null}
          <Fuss />
        </main>
      </GruppennameKontext.Provider>
    </MindestgruppeKontext.Provider>
  )
}

