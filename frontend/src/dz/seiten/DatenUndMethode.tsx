// Seite «Daten und Methode» (Schritt A7): Text nach dem Entwurf der Planungs-Sitzung (Teil A), Gestaltung nach
// Daten.dc.html. Kopf, Stand des Wetterdienstes und die Schwellen kommen aus der Route «Methode»; die Sätze mit einer
// Schwelle entstehen in `wert.tsx`. Die Fundstellen der Größenklassen stehen nur hier (FUNDSTELLEN); ein Test prüft ihre
// Grenzen gegen die Klassengrenzen der Route. Die offenen Daten sind gewöhnliche Links relativ zur Seite — unter dem
// Pfad-Anfang, den der Server mit <base> setzt, ohne ihn festzuschreiben. Antwortet die Route nicht, bleibt alles lesbar.
import { Link } from 'react-router-dom'

import { useMethode } from '../api'
import { Quellenzeile, ReiheHinweis } from '../teile/Reihe'
import { Textseite } from '../teile/Textseite'
import {
  grenzeEinzelneAnlage, grenzeGegeneinander, grundsatzSchwelle, offeneDatenSchwelle, type Schwellen,
} from '../wert'

/** Die Grenzen der Größenklassen im Recht — die eine Stelle der Fundstellen (Stand: gelesen am 10.12.2026). */
export const FUNDSTELLEN: { grenze: number; fundstelle: string; worum: string }[] = [
  { grenze: 2, fundstelle: 'EEG § 8 Abs. 5a', worum: 'Steckersolargerät: Module bis 2 kW, Wechselrichter bis 800 VA' },
  { grenze: 7, fundstelle: 'MsbG § 29 Abs. 1, § 30 Abs. 1', worum: 'Pflicht zum intelligenten Messsystem' },
  { grenze: 10, fundstelle: 'EEG § 48 Abs. 2', worum: 'Vergütungsstufe für Gebäudeanlagen' },
  { grenze: 15, fundstelle: 'MsbG § 30 Abs. 1', worum: 'Preisobergrenze des Messstellenbetriebs' },
  { grenze: 25, fundstelle: 'EEG § 9 Abs. 2, MsbG § 30 Abs. 1', worum: 'Steuerbarkeit, Begrenzung der Einspeisung' },
  { grenze: 30, fundstelle: 'EEG § 8 Abs. 1, EStG § 3 Nr. 72, UStG § 12 Abs. 3', worum: 'Netzanschluss, Steuerbefreiung, Nullsteuersatz' },
  { grenze: 40, fundstelle: 'EEG § 48 Abs. 2', worum: 'Vergütungsstufe für Gebäudeanlagen' },
]

/** Die offenen Dateien (Route `/api/dz/export/<name>.<endung>`). */
export const OFFENE_DATEIEN: { name: string; titel: string; inhalt: string }[] = [
  { name: 'monate', titel: 'Monate', inhalt: 'Jede Monatsreihe der Seiten für die ganze Community; Ertrag je kWp und Ertrag gegen Soll auch je Region und je Größenklasse' },
  { name: 'jahresertrag', titel: 'Jahresertrag', inhalt: 'Jahresertrag je kWp: ganze Community, je Region, je Größenklasse' },
  { name: 'anlagen', titel: 'Anlagen', inhalt: 'Zahl der Anlagen, Leistung, Speicher und Ausstattung: ganze Community, je Region, je Größenklasse' },
]
export const FORMATE = ['csv', 'json'] as const

/** Adresse einer offenen Datei, relativ zur Seite (der Pfad-Anfang kommt aus <base>). */
export function dateiAdresse(name: string, endung: string): string {
  return `api/dz/export/${name}.${endung}`
}

export const GITHUB = 'https://github.com/supernova1963/eedc-homeassistant'

function Grundsaetze({ s }: { s: Schwellen | null }) {
  return (
    <section id="grundsaetze" aria-labelledby="t-grundsaetze">
      <h2 className="sec" id="t-grundsaetze">Drei Grundsätze</h2>
      <div className="g g3">
        <div className="p">
          <span className="kl">Grundsatz 1</span>
          <p className="big">eedc rechnet, der Server zählt.</p>
          <p className="fn">
            Jede Kennzahl entsteht in der Anlage, aus den Zählern, die Home Assistant oder eine andere Quelle führt. Der
            Server sieht diese Zähler nie. Er bildet aus den gesendeten Monatswerten Summen, Mediane, Durchschnitte und
            Verteilungen. Wo er etwas hochrechnet oder ableitet, steht es an der Zahl.
          </p>
        </div>
        <div className="p">
          <span className="kl">Grundsatz 2</span>
          <p className="big">Jede Zahl nennt ihre Anlagen.</p>
          <p className="fn schwelle">{grundsatzSchwelle(s)} Wie belastbar eine Zahl ist, sagt ihre Anlagenzahl.</p>
        </div>
        <div className="p">
          <span className="kl">Grundsatz 3</span>
          <p className="big">Freiwillig und jederzeit widerrufbar.</p>
          <p className="fn">
            Geteilt wird nur, wenn der Betreiber es in eedc einschaltet. Dort lässt sich das Teilen wieder ausschalten und
            alles Gesendete löschen.
          </p>
        </div>
      </div>
    </section>
  )
}

function WasEedcSendet() {
  return (
    <section id="was-eedc-sendet" className="p" aria-labelledby="t-sendet">
      <h2 className="pt" id="t-sendet">Was eedc sendet</h2>
      <h3 className="kl">Einmal je Anlage</h3>
      <div className="tbx">
        <table className="tb">
          <thead><tr><th>Angabe</th><th>Genauigkeit</th></tr></thead>
          <tbody>
            <tr><td>Region</td><td>Bundesland, für Österreich, die Schweiz und Italien das Land. Die Postleitzahl wird schon in eedc zum Bundesland und verlässt die Anlage nicht. Lässt sie sich nicht zuordnen: «ohne Zuordnung».</td></tr>
            <tr><td>Leistung der Anlage</td><td>kWp, wie in eedc eingetragen</td></tr>
            <tr><td>Ausrichtung und Neigung</td><td>Himmelsrichtung in Stufen, Neigung in Grad</td></tr>
            <tr><td>Speicher</td><td>Kapazität in kWh</td></tr>
            <tr><td>Jahr der Inbetriebnahme</td><td>wenn in eedc gepflegt</td></tr>
            <tr><td>Soll des Jahres</td><td>kWh aus der PVGIS-Prognose der Anlage, wenn eine gepflegt ist</td></tr>
            <tr><td>Ausstattung</td><td>Wärmepumpe (mit Bauart und Art der Kühlung), E-Auto, Wallbox (mit Ladeleistung), Balkonkraftwerk (mit Modulleistung), Sonstiges (mit der Bezeichnung von höchstens drei Geräten)</td></tr>
            <tr><td>Technische Angaben</td><td>eedc-Version, Add-on oder eigenständige Installation, eine Kennung zum Aktualisieren und Löschen (siehe <Link to="/datenschutz">Datenschutz</Link>)</td></tr>
          </tbody>
        </table>
      </div>
      <h3 className="kl">Je abgeschlossenem Monat</h3>
      <p className="fn">Gesendet wird ein abgeschlossener Monat, wenn er Erzeugung hat und Einspeisung und Netzbezug erfasst sind.</p>
      <div className="tbx">
        <table className="tb">
          <thead><tr><th>Bereich</th><th>Werte</th></tr></thead>
          <tbody>
            <tr><td>Erzeugung und Haus</td><td>Erzeugung, Einspeisung, Netzbezug, Eigenverbrauch (kWh), Autarkie und Eigenverbrauch in Prozent, Soll des Monats aus PVGIS, vermiedenes CO₂</td></tr>
            <tr><td>Speicher</td><td>Ladung, Entladung, Ladung aus dem Netz</td></tr>
            <tr><td>Wärmepumpe</td><td>Strom, Heizwärme, Warmwasser, Strom fürs Kühlen, der Strom für Kühlen, Lüften und Entfeuchten, den eedc von der Arbeitszahl abzieht, und ob die Arbeitszahl des Monats belastbar ist</td></tr>
            <tr><td>E-Auto</td><td>Ladung gesamt, aus eigener Erzeugung und unterwegs, Kilometer, Rückspeisung ins Haus, Ladung und Kilometer für «Verbrauch je 100 km»</td></tr>
            <tr><td>Wallbox</td><td>Ladung, davon aus eigener Erzeugung, Zahl der Ladevorgänge</td></tr>
            <tr><td>Balkonkraftwerk</td><td>Erzeugung, Eigenverbrauch, Ladung und Entladung seines Speichers</td></tr>
            <tr><td>Sonstiges</td><td>Verbrauch der sonstigen Geräte</td></tr>
          </tbody>
        </table>
      </div>
      <p className="fn">
        <b>Wann.</b> Beim Einschalten und danach von selbst, wenn in eedc ein Monat gespeichert wird — etwa mit dem
        Monatsabschluss. Jede Sendung trägt alle abgeschlossenen Monate der Anlage — eine nachträgliche Korrektur in eedc
        kommt so auch hier an.
      </p>
      <p className="fn">
        <b>Was eedc nie sendet.</b> Name, Anlagenname, Adresse, Postleitzahl, Koordinaten · Zählerstände, Tages- und
        Stundenwerte · Namen von Sensoren und Geräten (Ausnahme: die Bezeichnung unter «Sonstiges», siehe oben) ·
        Zugangsdaten, Adressen im Heimnetz · Preise, Tarife, Kosten.
      </p>
    </section>
  )
}

const BEGRIFFE: [string, string][] = [
  ['Ertrag je kWp', 'Erzeugung der Module geteilt durch ihre Nennleistung.'],
  ['Soll', 'Erwartung des Standorts aus PVGIS, in eedc für die Anlage gerechnet (Ausrichtung, Neigung, Horizont). Der Server rechnet kein eigenes Soll.'],
  ['Ertrag gegen Soll', 'Erzeugung geteilt durch das Soll desselben Zeitraums, je Anlage.'],
  ['Autarkie', 'Anteil des Verbrauchs, den die eigene Erzeugung deckt.'],
  ['Eigenverbrauch', 'Anteil der Erzeugung, der im Haus bleibt.'],
  ['Arbeitszahl', 'Wärme geteilt durch Strom der Wärmepumpe, ohne den Strom für Kühlen, Lüften und Entfeuchten, den eedc abzieht. Passiv gekühlte Anlagen, Monate, die eedc als nicht belastbar meldet, und Monate mit einer Arbeitszahl über 10 bleiben außen vor.'],
  ['Wirkungsgrad des Speichers', 'Entladung geteilt durch Ladung. Werte unter 50 und über 100 Prozent zählen nicht.'],
  ['Vollzyklen', 'Entladung geteilt durch die Kapazität — eine Näherung.'],
  ['Netzladung des Speichers', 'Strom, den der Speicher aus dem Netz geladen hat; gezeigt für die Monate, in denen eedc eine Netzladung sendet.'],
  ['Verbrauch je 100 km', 'Ladung des E-Autos geteilt durch die gefahrenen Kilometer, mit Ladeverlusten. Neuere Fassungen von eedc senden dafür je Monat ein eigenes Wertepaar: die Ladung zu Hause und unterwegs der privaten E-Autos, für die Kilometer und Ladung vorliegen, und die Kilometer dieser Autos. Für Monate ohne dieses Paar zählt als Ladung zu Hause der Wert der Wallbox, dazu kommt, was unterwegs geladen wurde; Monate einer Anlage mit Wallbox, für die keine Ladung zu Hause gesendet wurde, zählen nicht. Für Anlagen, die zuletzt vor dem 27. September 2026 gesendet haben, gelten die Werte, wie sie gesendet wurden.'],
  ['Median', 'Der mittlere Wert: die Hälfte der Anlagen liegt darüber, die Hälfte darunter.'],
  ['Mittlere Hälfte', 'Der Bereich vom unteren bis zum oberen Viertel der Anlagen.'],
]

function WieDieZahlenEntstehen() {
  return (
    <section id="zahlen" className="p" aria-labelledby="t-zahlen">
      <h2 className="pt" id="t-zahlen">Wie die Zahlen entstehen</h2>
      <div className="tbx">
        <table className="tb">
          <thead><tr><th>Begriff</th><th>Bedeutung</th></tr></thead>
          <tbody>{BEGRIFFE.map(([b, d]) => <tr key={b}><td><b>{b}</b></td><td>{d}</td></tr>)}</tbody>
        </table>
      </div>
      <p className="fn">
        <b>Mehrere Monate.</b> Für «12 Monate», ein Jahr und «Gesamt» zählt jede Anlage mit den Monaten, die sie im
        Zeitraum gesendet hat. Ein Anteil wie Autarkie, Wirkungsgrad oder Sonnenanteil ist die Summe über diese Monate,
        geteilt durch die Summe der Bezugsgröße. Eine Menge wie Ertrag je kWp, Strom der Wärmepumpe oder Kilometer ist der
        Durchschnitt je Monat. Fehlende Monate werden nicht aufgefüllt. Summen zählen jede Anlage mit den Monaten, die sie
        gesendet hat.
      </p>
      <p className="fn">
        <b>Autarkie und Eigenverbrauch.</b> Für einen einzelnen Monat steht der Prozentwert, den eedc gesendet hat. Über
        mehrere Monate ist die Autarkie der Eigenverbrauch geteilt durch Eigenverbrauch und Netzbezug zusammen, der
        Eigenverbrauch der Eigenverbrauch geteilt durch die Erzeugung, höchstens 100 Prozent — je summiert über die Monate
        der Anlage.
      </p>
      <p className="fn"><b>Ausnahmen.</b> Drei Zahlen entstehen anders:</p>
      <ul className="cl">
        <li><span><b>Jahr auf «Prognose & Wetter».</b> Ertrag und Soll seit Januar sind die laufende Summe der Monatswerte.
          Der Monatswert ist der Median der Anlagen, die diesen Monat gesendet haben.</span></li>
        <li><span><b>Hochrechnung.</b> Für das laufende Jahr: der Ertrag bis zum letzten Monat plus das Soll der restlichen
          Monate. Sie ist als abgeleitet gekennzeichnet und keine Vorhersage.</span></li>
        <li><span><b>Jahresertrag.</b> Aus den letzten zwölf abgeschlossenen Monaten einer Anlage. Hat sie weniger, rechnet der Server
        mit ihrem Soll auf das Jahr hoch — ein Frühling zählt dann als Frühling, nicht als Zwölftel des Jahres; die Seite
        nennt, wie viele Werte hochgerechnet sind. Ohne Soll oder mit einem letzten Monat, der mehr als ein Jahr
        zurückliegt, gibt es keinen Jahresertrag.</span></li>
      </ul>
      <p className="fn">
        <b>Vorläufig.</b> Ein Monat kommt mit dem Monatsabschluss in eedc, also nach und nach. Der jüngste Monat heißt
        «vorläufig», solange weniger als 80 Prozent der Anlagen des Vormonats ihn gesendet haben. «12 Monate» und das
        laufende Jahr enden am jüngsten Monat, der nicht vorläufig ist.
      </p>
      <p className="fn">
        <b>Unmögliche Mengen.</b> Beim Speichern übergeht der Server Monate in der Zukunft, ohne Ertrag oder mit mehr als
        180 kWh je kWp. Bei der Auswertung zählt eine Menge nicht mit, wenn sie nicht sein kann: mehr Wärme als das
        Zehnfache des Stroms der Wärmepumpe, oder ein Verbraucher mit mehr als dem Zehnfachen dessen, was Erzeugung,
        Netzbezug und Speicher im Monat hergeben.
      </p>
      <p className="fn">
        <b>Rundung.</b> Gerundet wird kaufmännisch und einmal, am Server, auf die Stellen, die die Seite zeigt. Zahlen einer
        Seite und der offenen Daten stimmen überein. Große Summen zeigt die Seite in MWh oder GWh; die offenen Daten führen
        sie in kWh.
      </p>
    </section>
  )
}

function OeffentlicheReihen({ antwort }: { antwort: ReturnType<typeof useMethode> }) {
  const quelle = antwort.art === 'antwort' ? antwort.daten.quelle : null
  return (
    <section id="oeffentliche-reihen" className="p" aria-labelledby="t-reihen">
      <h2 className="pt" id="t-reihen">Öffentliche Reihen daneben</h2>
      <p className="fn">
        <b>Deutscher Wetterdienst.</b> Sonnenscheindauer und Lufttemperatur als Gebietsmittel je Bundesland und Monat
        (Reihe «Regional Averages», CC BY 4.0). Der Server holt die Reihe einmal am Tag; der Stand steht an jeder Fläche.
        Prozent des Mittels und Abweichung bilden wir aus der Reihe gegen ihr Mittel 1991 bis 2020. Diese Werte stehen
        immer als eigene Zahl neben den Werten aus Anlagen, nie mit ihnen verrechnet. Berlin führt der Wetterdienst mit
        Brandenburg, Hamburg und Bremen mit Niedersachsen; für Österreich und die Schweiz gibt es diese Reihe nicht.
      </p>
      {quelle ? <><ReiheHinweis quelle={quelle} /><Quellenzeile quelle={quelle} abgeleitet={null} /></> : null}
      <p className="fn">
        <b>PVGIS.</b> Das Soll stammt aus PVGIS, dem Rechner der Europäischen Kommission, und wird in eedc für die Anlage
        abgerufen. Es beruht auf einem anderen Zeitraum als das Mittel des Wetterdienstes: «Ertrag gegen Soll» und
        «Sonnenschein gegen Mittel» zeigen dieselbe Richtung, nicht dieselbe Größe.
      </p>
    </section>
  )
}

function Groessenklassen() {
  return (
    <section id="groessenklassen" className="p" aria-labelledby="t-klassen">
      <h2 className="pt" id="t-klassen">Größenklassen und ihre Grenzen im Recht</h2>
      <p className="fn">
        Die Klassen folgen Grenzen des deutschen Rechts. Jede obere Grenze gehört zur unteren Klasse. eedc sendet die
        Leistung der Anlage in kWp, wie sie in eedc eingetragen ist; die Gesetze sprechen von installierter Leistung.
      </p>
      <div className="tbx">
        <table className="tb grenzen">
          <thead><tr><th className="num">Grenze</th><th>Fundstelle</th><th>Worum es geht</th></tr></thead>
          <tbody>
            {FUNDSTELLEN.map((f) => (
              <tr key={f.grenze}><td className="num" data-grenze={f.grenze}>{f.grenze} kW</td><td>{f.fundstelle}</td><td>{f.worum}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="fn">
        Gelesen am 10.12.2026 auf gesetze-im-internet.de (EEG 2023 und MsbG in der Fassung vom 18.12.2025). Keine
        Rechtsberatung. Drei Hinweise: Genau 25,0 kW gehört hier zur unteren Klasse, nach § 9 EEG zur oberen. Die Klasse
        «Balkonkraftwerk bis 800 Wp» folgt der Leistung der Module, nicht der Grenze von 800 VA am Wechselrichter — dessen
        Leistung sendet eedc nicht. Für Anlagen in Österreich und der Schweiz gelten dieselben Klassen, ihre Grenzen haben
        dort keine rechtliche Bedeutung.
      </p>
    </section>
  )
}

function Grenzen({ s }: { s: Schwellen | null }) {
  return (
    <section id="grenzen" className="p" aria-labelledby="t-grenzen">
      <h2 className="pt" id="t-grenzen">Grenzen dieser Statistik</h2>
      <ul className="cl">
        <li><span><b>Einzelne Anlagen.</b> <span className="schwelle">{grenzeEinzelneAnlage(s)} {grenzeGegeneinander(s)}</span> Bekannt sind dann Bundesland und Größenklasse, nie Name oder Adresse.</span></li>
        <li><span><b>Nicht repräsentativ.</b> Hier stehen Anlagen von eedc-Anwendern. Sie sind überdurchschnittlich ausgestattet; die Zahlen beschreiben diese Community, nicht den deutschen Durchschnitt.</span></li>
        <li><span><b>Selbst gemessen.</b> Der Server kann nichts nachrechnen. Ein falsch zugeordneter Zähler in einer Anlage steht in den Zahlen — in einer Gruppe mit einer Anlage ganz.</span></li>
        <li><span><b>Ein Monat Verzug.</b> Die Seite ist eine Monatsstatistik. Der jüngste Monat ist anfangs dünn besetzt.</span></li>
        <li><span><b>Zahlen ändern sich rückwirkend.</b> Jede Sendung ersetzt den Verlauf einer Anlage; eine gelöschte Anlage verschwindet aus allen Monaten.</span></li>
        <li><span><b>Ältere Versionen.</b> Das Soll sendet eedc seit Version 4.0.22. Anlagen mit älterer Version oder ohne PVGIS-Prognose fehlen in «Ertrag gegen Soll».</span></li>
        <li><span><b>Speicher.</b> Der Wirkungsgrad ist nur zwischen Speichern gleicher Kopplung vergleichbar (am Wechselstrom oder am Gleichstrom gemessen). Die Kopplung sendet eedc nicht.</span></li>
      </ul>
    </section>
  )
}

function OffeneDaten({ s }: { s: Schwellen | null }) {
  return (
    <section id="offene-daten" className="p" aria-labelledby="t-offen">
      <h2 className="pt" id="t-offen">Offene Daten</h2>
      <p className="fn">Die Zahlen dieser Seiten gibt es als Datei, je als CSV und als JSON:</p>
      <div className="tbx">
        <table className="tb offene-daten">
          <thead><tr><th>Datei</th><th>Inhalt</th><th>Laden</th></tr></thead>
          <tbody>
            {OFFENE_DATEIEN.map((d) => (
              <tr key={d.name}>
                <td><b>{d.titel}</b></td>
                <td>{d.inhalt}</td>
                <td className="laden">
                  {FORMATE.map((e, i) => (
                    <span key={e}>{i ? ' · ' : null}<a href={dateiAdresse(d.name, e)}>{e.toUpperCase()}</a></span>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="fn">
        Jede Zeile nennt ihre Anlagenzahl. <span className="schwelle">{offeneDatenSchwelle(s)}</span> Die Verbindung aus
        Region und Größenklasse steht nicht in den Dateien, eine Kennung nie. Die Werte des Deutschen Wetterdienstes sind
        nicht enthalten; sie gibt es an der Quelle.
      </p>
      <p className="fn">
        <b>Lizenz:</b> CC BY 4.0. Quellenangabe: «eedc Community, energy.raunet.eu». Jede Datei nennt ihren Stand. Eine
        weitergegebene Datei ändert sich nicht mehr, auch wenn eine Anlage später gelöscht wird.
      </p>
      <p className="fn">Format der CSV-Dateien: UTF-8, Komma als Trennzeichen, Punkt als Dezimalzeichen, erste Zeile mit Quelle und Lizenz.</p>
    </section>
  )
}

function Mitmachen() {
  return (
    <section id="mitmachen" className="p" aria-labelledby="t-mitmachen">
      <h2 className="pt" id="t-mitmachen">Mitmachen</h2>
      <ol className="schritte">
        <li>eedc installieren — als Add-on in Home Assistant oder eigenständig.</li>
        <li>Den ersten Monat abschließen.</li>
        <li>In eedc unter «Einstellungen → Stammdaten → Community-Share» das Teilen einschalten.</li>
      </ol>
      <p className="fn">
        Löschen: in eedc unter «Einstellungen → Stammdaten → Community-Share» mit «Geteilte Daten löschen». Die Daten der
        Anlage sind danach vom Server entfernt.
      </p>
      <div className="btns">
        <a className="btn pri" href={GITHUB}>eedc ansehen</a>
        <Link className="btn" to="/datenschutz">Datenschutz</Link>
      </div>
    </section>
  )
}

export function DatenUndMethode() {
  const antwort = useMethode()
  const kopf = antwort.art === 'antwort' ? antwort.daten.kopf : null
  const s: Schwellen | null = kopf ? { mindestgruppe: kopf.mindestgruppe, quartile_ab: kopf.quartile_ab } : null
  return (
    <Textseite titel="Daten und Methode" kopf={kopf} statusleiste
      lead="Woher die Zahlen dieser Seiten kommen, wie sie gebildet werden und wo ihre Grenzen liegen — und wie du sie weiterverwenden kannst.">
      <Grundsaetze s={s} />
      <div className="stapel">
        <WasEedcSendet />
        <WieDieZahlenEntstehen />
        <div className="g g2">
          <OeffentlicheReihen antwort={antwort} />
          <Groessenklassen />
        </div>
        <Grenzen s={s} />
        <div className="g g2">
          <OffeneDaten s={s} />
          <Mitmachen />
        </div>
      </div>
    </Textseite>
  )
}
