// Seite «Prognose und Wetter im Rückblick» (Schritt A6): Flächen nach der Antwort der Route `wetter`
// (backend/api/dz_wetter.py), Gestaltung nach Prognosen.dc.html. Werte aus Anlagen kommen über die Antwortform
// (wert.tsx); Werte der öffentlichen Reihe stehen als eigene Zahl oder Linie daneben, mit Quellenzeile (teile/Reihe.tsx),
// und werden nie mit Werten aus Anlagen verrechnet. Die Seite formatiert, setzt Balken und ordnet Zeilen nach dem Wert;
// sie bildet keine Summe, keinen Anteil und keine Hochrechnung — alles steht in der Antwort. Texte sind Entwürfe
// (Bau-Konzept §2 Regel 10) und nennen nur, was immer stimmt; kein Satz über einzelne Monate.
import { useState } from 'react'

import { achsenEnde, laenge, prozentText } from '../diagramme/Balken'
import { Kennzeile, Zahlkachel } from '../diagramme/Kachel'
import { Linie, type LinienPunkt, type LinienReihe } from '../diagramme/Linie'
import { datum, mitEinheit, mitVorzeichen, monatAllein, monatsKuerzel, monatsname, zahl } from '../format'
import { regionsname, reihenname } from '../regionen'
import { useRoute } from '../api'
import { Filterzeile } from '../teile/Filterzeile'
import { Flaeche } from '../teile/Flaeche'
import { Quellenzeile, ReiheHinweis, reiheSatz } from '../teile/Reihe'
import { Seitenrahmen } from '../teile/Seitenrahmen'
import type { LandZeile, Quelle, Sonne, WetterAntwort, WetterJahr } from '../typen'
import { EIGENE_FILTER, useFilter } from '../useFilter'
import { GEMEINSAME_REIHEN, REIHE_FEHLT, WertAnzahl, WertN, WertText, WertZahl, ohneAnlage, zahlOderLuecke } from '../wert'

const kwhKwp = (x: number) => mitEinheit(x, 'kWh/kWp')
const proz = (x: number) => `${zahl(x)} %`
const grossKwh = (x: number) => <>{zahl(x)}<small>kWh/kWp</small></>
const grossProz = (x: number) => <>{zahl(x)}<small>%</small></>

function monatsZahl(monat: string): number {
  return Number(monat.slice(5, 7))
}

/** Die Region der Seite ohne Reihe (für den Satz) — oder `null`. */
function ohneReihe(a: WetterAntwort): string | null {
  return a.sonne_und_ertrag.ohne_reihe && a.filter.r ? a.filter.r : null
}

/** Name der Reihe der Seite («Deutschland», «Hessen», «Niedersachsen mit Hamburg und Bremen»). */
function reiheDerSeite(a: WetterAntwort): string {
  return a.sonne_und_ertrag.reihe ? reihenname(a.sonne_und_ertrag.reihe) : ''
}

// ── Kacheln ─────────────────────────────────────────────────────────────────────────────────────────────

function SonnenKachel({ a, j }: { a: WetterAntwort; j: WetterJahr }) {
  const satz = reiheSatz(a.quelle, ohneReihe(a))
  const s = j.sonnenschein
  return (
    <Zahlkachel titel={`Sonnenschein ${j.jahr}`}
      fuss={satz ?? (s ? `des Mittels 1991–2020, ${reiheDerSeite(a)}, Januar bis ${monatAllein(s.bis)}` : 'kein Wert der Reihe')}>
      {satz === null && s ? grossProz(s.prozent) : <span className="unter">–</span>}
    </Zahlkachel>
  )
}

function Kacheln({ a }: { a: WetterAntwort }) {
  const j = a.jahr
  if (!j) {
    return <p className="note">Für {a.sonne_und_ertrag.jahr} liegt noch kein abgeschlossener Monat vor.</p>
  }
  const letzter = j.aufgelaufen[j.aufgelaufen.length - 1]
  const bis = monatAllein(j.bis)
  return (
    <>
      <div className="g g6 wetter-kacheln">
        <Zahlkachel titel={`Ertrag ${j.jahr} bis ${bis}`} fuss={<>Summe der Monatswerte seit Januar · {bis}: <WertAnzahl w={letzter.ertrag_je_kwp} /></>}>
          <WertZahl w={letzter.ertrag_je_kwp} format={grossKwh} />
        </Zahlkachel>
        <Zahlkachel titel={`Ertrag gegen Soll ${j.jahr}`} fuss={<>Median, Januar bis {bis} · <WertAnzahl w={j.ertrag_gegen_soll} /></>}>
          <WertZahl w={j.ertrag_gegen_soll} format={grossProz} />
        </Zahlkachel>
        <SonnenKachel a={a} j={j} />
        {j.hochrechnung ? (
          <Zahlkachel titel={`Hochrechnung ${j.jahr}`}
            fuss={<>abgeleitet: Ertrag bis {bis} plus Soll der fehlenden Monate · <WertAnzahl w={j.hochrechnung.lage} /></>}>
            <WertZahl w={j.hochrechnung.lage} format={grossKwh} />
          </Zahlkachel>
        ) : null}
        <Zahlkachel titel={`Soll ${j.jahr}, ganzes Jahr`} fuss={<>laut PVGIS, Median · <WertAnzahl w={j.soll_jahr_je_kwp} /></>}>
          <WertZahl w={j.soll_jahr_je_kwp} format={grossKwh} />
        </Zahlkachel>
      </div>
      {j.sonnenschein && reiheSatz(a.quelle, ohneReihe(a)) === null ? <Quellenzeile quelle={a.quelle} abgeleitet="Prozent" /> : null}
    </>
  )
}

// ── Wetter und Ertrag ───────────────────────────────────────────────────────────────────────────────────

function SonneUndErtrag({ a }: { a: WetterAntwort }) {
  const s = a.sonne_und_ertrag
  const satz = reiheSatz(a.quelle, ohneReihe(a))
  const sonnenName = `Sonnenscheindauer gegen Mittel 1991–2020, ${reiheDerSeite(a)}`
  const punkte: LinienPunkt[] = Array.from({ length: 12 }, (_, i) => {
    const e = s.monate.find((m) => monatsZahl(m.monat) === i + 1)
    return {
      x: monatsKuerzel(i + 1),
      titel: e ? monatsname(e.monat) : monatsKuerzel(i + 1),
      werte: {
        egs: e?.ertrag_gegen_soll,
        sonne: e && satz === null && e.sonnenschein ? { oeffentlich: e.sonnenschein.prozent } : undefined,
      },
    }
  })
  const reihen: LinienReihe[] = [{ schluessel: 'egs', name: 'Ertrag gegen Soll, Median', farbe: 'akt' }]
  if (satz === null) reihen.push({ schluessel: 'sonne', name: sonnenName, farbe: 'c1' })
  return (
    <Flaeche klasse="p w2" titel={`Sonne und Ertrag ${s.jahr}`} unter="Beide in Prozent ihres langjährigen Werts. 100 = wie im langjährigen Mittel.">
      <ReiheHinweis quelle={a.quelle} ohneReihe={ohneReihe(a)} />
      <div className="leg">
        <span><i className="key" />Ertrag gegen Soll, Median</span>
        {satz === null ? <span><i className="key c1" />{sonnenName}</span> : null}
      </div>
      <Linie punkte={punkte} reihen={reihen} format={proz}
        beschreibung={`Ertrag gegen Soll${satz === null ? ' und Sonnenscheindauer gegen Mittel' : ''} je Monat ${s.jahr}`} />
      <p className="fn">
        Das Soll aus PVGIS beruht auf einem anderen Zeitraum als das Mittel 1991–2020; die Linien zeigen dieselbe Richtung,
        nicht dieselbe Größe. Ein Monat {ohneAnlage(a.kopf.mindestgruppe)} bleibt eine Lücke.
      </p>
      {satz === null ? <Quellenzeile quelle={a.quelle} abgeleitet="Prozent" /> : null}
    </Flaeche>
  )
}

function LandZeileAnsicht({ z, ende, fehlt }: { z: LandZeile; ende: number; fehlt: boolean }) {
  const s: Sonne | null = fehlt ? null : z.sonnenschein
  const name = z.region === null ? 'Deutschland' : regionsname(z.region)
  const titel = `${name}${z.gemeinsam ? ` (Reihe ${reihenname(z.reihe)})` : ''}`
  return (
    <div className={`hrow land${z.gewaehlt ? ' hervor' : ''}${z.region === null ? ' summe' : ''}`} data-region={z.region ?? 'DE'}>
      <span className="nm" title={titel}>{name}</span>
      <div className="htrack">
        {s ? <div className="hbar c1" style={{ width: prozentText(laenge(s.prozent, ende)) }} /> : null}
        <i className="mitte" style={{ left: prozentText(laenge(100, ende)) }} />
      </div>
      <span className="v">{s ? zahl(s.prozent) : '–'}</span>
      <span className="n">{s ? zahl(s.stunden, 1) : '–'}</span>
      <span className="egs"><WertZahl w={z.ertrag_gegen_soll} format={proz} />{zahlOderLuecke(z.ertrag_gegen_soll) !== null
        ? <small> <WertN w={z.ertrag_gegen_soll} /></small> : null}</span>
    </div>
  )
}

function Laender({ a }: { a: WetterAntwort }) {
  const l = a.laender
  const fehlt = a.quelle.status !== 'ok'
  const nachWert = (z: LandZeile) => z.sonnenschein?.prozent ?? -1
  const laender = l.zeilen.filter((z) => z.region !== null).sort((x, y) => nachWert(y) - nachWert(x))
  const deutschland = l.zeilen.filter((z) => z.region === null)
  const ende = achsenEnde(Math.max(100, ...l.zeilen.map((z) => (fehlt ? 0 : z.sonnenschein?.prozent ?? 0))))
  return (
    <Flaeche klasse="p w1" titel={l.monat ? `Sonnenschein im ${monatsname(l.monat)}` : 'Sonnenschein je Land'}
      unter="Prozent des Mittels 1991–2020 und Stunden je Land; daneben Ertrag gegen Soll der Anlagen des Landes, Median">
      <ReiheHinweis quelle={a.quelle} />
      <div className="hrows laender">
        <div className="hrow land hhead" aria-hidden="true">
          <span>Land</span><span /><span className="v">%</span><span className="n">Std.</span><span className="egs">Ertrag/Soll</span>
        </div>
        {[...laender, ...deutschland].map((z) => <LandZeileAnsicht key={z.region ?? 'DE'} z={z} ende={ende} fehlt={fehlt} />)}
      </div>
      <p className="fn">
        Der Strich im Balken markiert 100 % des Mittels. Die Spalte «Ertrag/Soll» zeigt den Median mit der Zahl der Anlagen;
        sie hängt nicht am Wetterdienst. {GEMEINSAME_REIHEN}
      </p>
      <p className="fn">
        Die Zeile «Deutschland» zählt bei «Ertrag gegen Soll» die Anlagen der deutschen Regionen; die Monatstabelle zählt
        alle Anlagen der Auswahl.
      </p>
      <Quellenzeile quelle={a.quelle} abgeleitet="Prozent" />
    </Flaeche>
  )
}

// ── Das Jahr ────────────────────────────────────────────────────────────────────────────────────────────

function JahrLinie({ j }: { j: WetterJahr }) {
  const bisNr = monatsZahl(j.bis)
  const h = j.hochrechnung && zahlOderLuecke(j.hochrechnung.lage) !== null ? j.hochrechnung.lage : null
  const sollJahr = zahlOderLuecke(j.soll_jahr_je_kwp) !== null ? j.soll_jahr_je_kwp : null
  const weiter = bisNr < 12
  const punkte: LinienPunkt[] = Array.from({ length: 12 }, (_, i) => {
    const nr = i + 1
    const e = j.aufgelaufen.find((m) => monatsZahl(m.monat) === nr)
    const p: LinienPunkt = { x: monatsKuerzel(nr), titel: `${monatsKuerzel(nr)} ${j.jahr}`, werte: { ertrag: e?.ertrag_je_kwp, soll: e?.soll_je_kwp } }
    if (weiter && nr === bisNr && e) {
      p.werte.hoch = h ? e.ertrag_je_kwp : undefined
      p.werte.solljahr = sollJahr ? e.soll_je_kwp : undefined
      p.nurLinie = ['hoch', 'solljahr']
    }
    if (weiter && nr === 12) {
      p.werte.hoch = h ?? undefined
      p.werte.solljahr = sollJahr ?? undefined
    }
    return p
  })
  const reihen: LinienReihe[] = [
    { schluessel: 'ertrag', name: 'Ertrag', farbe: 'akt' },
    { schluessel: 'soll', name: 'Soll laut PVGIS', farbe: 'mute' },
  ]
  if (weiter && h) reihen.push({ schluessel: 'hoch', name: 'Hochrechnung, abgeleitet', farbe: 'akt', gestrichelt: true })
  if (weiter && sollJahr) reihen.push({ schluessel: 'solljahr', name: 'Soll des ganzen Jahres', farbe: 'mute', gestrichelt: true })
  return (
    <Flaeche klasse="p w2" titel={`Jahr ${j.jahr}: Ertrag und Soll`} unter="Aufgelaufene kWh je kWp seit Januar, laufende Summe der Monatswerte">
      <div className="leg">
        <span><i className="key" />Ertrag</span>
        <span><i className="key mute" />Soll laut PVGIS bis {monatAllein(j.bis)}</span>
        {weiter && h ? <span><i className="key strich" />Hochrechnung bis Dezember, abgeleitet</span> : null}
        {weiter && sollJahr ? <span><i className="key strich mute" />Soll des ganzen Jahres</span> : null}
      </div>
      <Linie punkte={punkte} reihen={reihen} format={kwhKwp} beschreibung={`Aufgelaufener Ertrag und Soll je kWp, ${j.jahr}`} />
      <p className="fn">
        {j.hochrechnung
          ? <>Gestrichelt: vom Stand Ende {monatAllein(j.bis)} zur Hochrechnung — der Ertrag bis {monatAllein(j.bis)} plus das
            Soll der fehlenden Monate, abgeleitet, keine Vorhersage — und zum Soll des ganzen Jahres. Dazwischen liegen keine
            Werte. </>
          : <>Das Jahr ist abgeschlossen; eine Hochrechnung gibt es nur im laufenden Jahr. </>}
        Der Monatswert ist der Median der Anlagen, die den Monat gesendet haben; die Linien sind die laufende Summe dieser
        Monatswerte.
      </p>
    </Flaeche>
  )
}

function JahrInZahlen({ a, j }: { a: WetterAntwort; j: WetterJahr }) {
  const letzter = j.aufgelaufen[j.aufgelaufen.length - 1]
  const bis = monatAllein(j.bis)
  const satz = reiheSatz(a.quelle, ohneReihe(a))
  const s = j.sonnenschein
  return (
    <Flaeche klasse="p w1" titel={`Jahr ${j.jahr} in Zahlen`} unter="kWh je kWp; Ertrag und Soll als laufende Summe der Monatswerte">
      <div>
        <Kennzeile name={`Ertrag bis ${bis}`}><WertText w={letzter.ertrag_je_kwp} format={kwhKwp} /></Kennzeile>
        <Kennzeile name={`Soll laut PVGIS bis ${bis}`}><WertText w={letzter.soll_je_kwp} format={kwhKwp} /></Kennzeile>
        <Kennzeile name="Ertrag gegen Soll"><WertText w={j.ertrag_gegen_soll} format={proz} /></Kennzeile>
        {j.hochrechnung ? (
          <Kennzeile name="Hochrechnung für das ganze Jahr" zusatz="abgeleitet: Ertrag plus Soll der fehlenden Monate">
            <WertText w={j.hochrechnung.lage} format={kwhKwp} />
          </Kennzeile>
        ) : null}
        <Kennzeile name="Soll für das ganze Jahr"><WertText w={j.soll_jahr_je_kwp} format={kwhKwp} /></Kennzeile>
        <Kennzeile name="Anlagen mit mindestens einem Monat"><WertZahl w={j.anlagen} format={(x) => zahl(x)} /></Kennzeile>
        <Kennzeile name={`Sonnenschein Januar bis ${s ? monatAllein(s.bis) : bis}`}
          zusatz={satz === null ? `gegen Mittel 1991–2020, ${reiheDerSeite(a)}` : undefined}
          danach={satz === null && s ? `${zahl(s.stunden, 1)} von ${zahl(s.mittel, 1)} Stunden im Mittel` : undefined}>
          {satz !== null ? <span className="unter satz">{satz}</span> : s ? proz(s.prozent) : <span className="unter">–</span>}
        </Kennzeile>
      </div>
      <p className="fn">Das Soll des ganzen Jahres zählt nur Anlagen mit Jahres-Soll{j.hochrechnung ? '; die Hochrechnung rechnet mit diesem Soll' : ''}.</p>
      {satz === null && s ? <Quellenzeile quelle={a.quelle} abgeleitet="Prozent" /> : null}
    </Flaeche>
  )
}

function MonateTabelle({ a, jahr }: { a: WetterAntwort; jahr: number }) {
  const satz = reiheSatz(a.quelle, ohneReihe(a))
  const vorlaeufig = a.kopf.vorlaeufig ? a.kopf.juengster_monat : null
  const strich = <span className="dim">–</span>
  return (
    <Flaeche klasse="p w2" titel={`Monate ${jahr} neben dem Wetterdienst`}
      unter={`Ertrag und Ertrag gegen Soll aus den Anlagen, Median; Sonnenschein und Temperatur der Reihe${satz === null ? ` ${reiheDerSeite(a)}` : ''}`}>
      <ReiheHinweis quelle={a.quelle} ohneReihe={ohneReihe(a)} />
      <div className="tbx">
        <table className="tb monate-wetter">
          <thead>
            <tr>
              <th>Monat</th><th className="num">kWh/kWp</th><th className="num">Anlagen</th><th className="num">Ertrag/Soll</th>
              <th className="num">Sonne h</th><th className="num">Sonne %</th><th className="num">°C</th><th className="num">Abw. °C</th>
            </tr>
          </thead>
          <tbody>
            {a.monate.map((m) => {
              const s = satz === null ? m.sonnenschein : null
              const t = satz === null ? m.temperatur : null
              return (
                <tr key={m.monat} data-monat={m.monat}>
                  <td>{monatAllein(m.monat)}{m.monat === vorlaeufig ? <small className="tb-zus vorl">vorläufig</small> : null}</td>
                  <td className="num"><WertZahl w={m.ertrag_je_kwp} format={(x) => zahl(x, 1)} /></td>
                  <td className="num dim"><WertN w={m.ertrag_je_kwp} /></td>
                  <td className="num">
                    <WertZahl w={m.ertrag_gegen_soll} format={proz} />
                    {zahlOderLuecke(m.ertrag_gegen_soll) !== null ? <small className="tb-zus"><WertAnzahl w={m.ertrag_gegen_soll} /></small> : null}
                  </td>
                  <td className="num">{s ? zahl(s.stunden, 1) : strich}</td>
                  <td className="num">{s ? zahl(s.prozent) : strich}</td>
                  <td className="num">{t ? mitVorzeichen(t.grad, 1, false) : strich}</td>
                  <td className="num">{t ? mitVorzeichen(t.abweichung, 1) : strich}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="fn">
        Sonnenschein in Stunden und in Prozent des Mittels 1991–2020, Temperatur in Grad und als Abweichung vom Mittel
        1991–2020.{vorlaeufig && a.monate.some((m) => m.monat === vorlaeufig) ? ' Der vorläufige Monat füllt sich, bis alle Anlagen gemeldet haben.' : ''}
      </p>
      {satz === null ? <Quellenzeile quelle={a.quelle} /> : null}
    </Flaeche>
  )
}

function Quellen({ quelle }: { quelle: Quelle }) {
  return (
    <Flaeche klasse="p w1" titel="Die Quellen daneben" unter="Eigene Zahl oder Linie, nie mit Werten der Anlagen verrechnet">
      <dl className="dl">
        <dt>PVGIS</dt>
        <dd>Langjähriges Soll des Standorts. eedc rechnet es je Anlage mit Ausrichtung, Neigung und Horizont; der Server
          erhält nur das Ergebnis.</dd>
        <dt>DWD</dt>
        <dd>
          <a href={quelle.adresse} rel="noopener noreferrer">{quelle.name}</a>: Gebietsmittel der Sonnenscheindauer und der
          Temperatur je Land und Monat, {quelle.lizenz}; das Mittel ist 1991–2020. Der Server lädt die Reihe einmal am Tag.
          {' '}{quelle.status === 'ok' && quelle.stand ? `Stand ${datum(quelle.stand)}.` : REIHE_FEHLT}
        </dd>
      </dl>
    </Flaeche>
  )
}

function Inhalt({ a }: { a: WetterAntwort }) {
  const jahr = a.sonne_und_ertrag.jahr
  return (
    <>
      <Kacheln a={a} />
      <div className="sec">Wetter und Ertrag</div>
      <div className="row">
        <SonneUndErtrag a={a} />
        <Laender a={a} />
      </div>
      <div className="sec">Das Jahr {jahr}</div>
      {a.jahr ? (
        <div className="row">
          <JahrLinie j={a.jahr} />
          <JahrInZahlen a={a} j={a.jahr} />
        </div>
      ) : null}
      <div className="row">
        <MonateTabelle a={a} jahr={jahr} />
        <Quellen quelle={a.quelle} />
      </div>
    </>
  )
}

function StandWetterdienst({ quelle }: { quelle: Quelle }) {
  return (
    <span>Wetterdienst <b>{quelle.status === 'ok' && quelle.stand ? `Stand ${datum(quelle.stand)}` : 'noch keine Reihe'}</b></span>
  )
}

export function Wetter() {
  const { filter, setze, zuruecksetzen, anlageInAdresse } = useFilter()
  const [versuch, setVersuch] = useState(0)
  const zustand = useRoute<WetterAntwort>('wetter', filter, EIGENE_FILTER.wetter, versuch)
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  return (
    <Seitenrahmen
      titel="Prognose und Wetter im Rückblick"
      gruppe={a?.filter.r ? regionsname(a.filter.r) : null}
      gruppenname={null}
      lead="Ertrag und Wetter nebeneinander: der Ertrag gegen das langjährige Soll aus PVGIS, der Sonnenschein gegen das Mittel 1991–2020 des Deutschen Wetterdienstes, und was das laufende Jahr bis Dezember erwarten lässt."
      filterzeile={<Filterzeile antwort={a} filter={filter} setze={setze} eigene={EIGENE_FILTER.wetter} />}
      zustand={zustand}
      anlageInAdresse={anlageInAdresse}
      zuruecksetzen={() => zuruecksetzen(EIGENE_FILTER.wetter)}
      nochmal={() => setVersuch((v) => v + 1)}
      status={(antwort) => <StandWetterdienst quelle={antwort.quelle} />}
    >
      {(antwort) => <Inhalt a={antwort} />}
    </Seitenrahmen>
  )
}
