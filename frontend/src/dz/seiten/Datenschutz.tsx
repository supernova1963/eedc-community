// Seite «Datenschutz» der neuen Oberfläche (Schritt A7): die Abschnitte 2, 3.1, 3.2, 4 (bis auf die berichtigte
// Schaltfläche), 7, 9, 10 und 11 wörtlich aus der Erklärung der alten Oberfläche (frontend/src/pages/Datenschutz.tsx,
// entfernt in Schritt A8), die Abschnitte 1 (Kasten), 3.3, 3.4, 3.5, 5, 6 und 8 nach dem Entwurf der Planungs-Sitzung (Teil B). Die zwei Sätze mit
// einer Schwelle entstehen in `wert.tsx` aus dem Kopf der Route «Methode»; antwortet sie nicht, stehen sie ohne Zahl.
// Schritt A8: 3.4 und die Zeile «IP-Adresse bei Lösch-Anfragen» in 6 nennen die Löschfrist aus
// backend/core/ip_loeschfrist.py; 7 nennt den Weg zum Löschen in eedc mit den Bezeichnungen der App.
// 11.12.2026 (Gernot): 3.1 ohne «anonymisiert» (Spalte «Vergröberung») — 3.3 sagt selbst, dass der Wert einer einzelnen
// Anlage erscheinen kann.
// 11.12.2026 (Wortlaut von Gernot abgenommen): 3.4 und 6 nennen «höchstens 7 Tage» für die Server-Logs (Aufbewahrung
// des Proxys), die Sperrliste und die Zählung der Zugriffe je Tag (backend/core/zugriffe_zaehler.py).
import { useMethode } from '../api'
import { Textseite } from '../teile/Textseite'
import { datenschutzAuswertung, datenschutzKasten, type Schwellen } from '../wert'

export function Datenschutz() {
  const antwort = useMethode()
  const kopf = antwort.art === 'antwort' ? antwort.daten.kopf : null
  const s: Schwellen | null = kopf ? { mindestgruppe: kopf.mindestgruppe, quartile_ab: kopf.quartile_ab } : null
  return (
    <Textseite titel="Datenschutzerklärung" kopf={kopf}>
      <div className="p recht">
        <section>
          <h2 className="pt">1. Datenschutz auf einen Blick</h2>
          <p>
            Der Schutz Ihrer Daten ist uns wichtig. Diese Datenschutzerklärung informiert Sie darüber, welche Daten wir
            erheben und wie wir diese verwenden.
          </p>
          <div className="note kasten">
            <h3>Zusammenfassung</h3>
            <ul className="cl">
              <li>Keine persönlichen Daten: Name, Adresse und E-Mail werden nicht gespeichert.</li>
              <li>Die Postleitzahl wird schon in eedc zum Bundesland; nur das Bundesland wird gesendet.</li>
              <li>Die Kennung einer Anlage enthält keine Anlagendaten.</li>
              <li className="schwelle">{datenschutzKasten(s)}</li>
              <li>Sie können Ihre Daten jederzeit löschen.</li>
              <li>Keine Cookies, kein Tracking, keine Werbung.</li>
            </ul>
          </div>
        </section>

        <section>
          <h2 className="pt">2. Verantwortlicher</h2>
          <p>
            <b>Gernot Rau</b><br />Am Sträßchen 3<br />51588 Nümbrecht<br />Deutschland
          </p>
          <p>E-Mail: <a href="mailto:gernot.rau@icloud.com">gernot.rau@icloud.com</a></p>
        </section>

        <section>
          <h2 className="pt">3. Welche Daten werden erhoben?</h2>
          <h3>3.1 Anlagendaten (bei freiwilliger Teilnahme)</h3>
          <p>
            Wenn Sie Ihre PV-Anlagendaten mit der Community teilen, werden folgende Daten
            gespeichert:
          </p>
          <div className="tbx">
            <table className="tb">
              <thead><tr><th>Datum</th><th>Zweck</th><th>Vergröberung</th></tr></thead>
              <tbody>
                <tr><td>Region (Bundesland)</td><td>Regionaler Vergleich</td><td>PLZ → 2-Buchstaben-Code</td></tr>
                <tr><td>Anlagenleistung (kWp)</td><td>Spez. Ertrag berechnen</td><td>Gerundet auf 0,1 kWp</td></tr>
                <tr><td>Ausrichtung/Neigung</td><td>Vergleich ähnlicher Anlagen</td><td>Kategorisiert</td></tr>
                <tr><td>Monatserträge (kWh)</td><td>Benchmark-Berechnung</td><td>Gerundet</td></tr>
                <tr>
                  <td>Ausstattung</td><td>Statistik (% mit Speicher, etc.)</td>
                  <td>Ja/Nein; bei «Sonstiges» zusätzlich die Bezeichnung der Geräte (höchstens drei, wie in der Vorschau vor dem Teilen gezeigt)</td>
                </tr>
                <tr><td>Komponenten-Daten</td><td>Benchmark (Speicher, WP, E-Auto, Wallbox, BKW)</td><td>Nur aggregierte Werte (kWh/Monat)</td></tr>
              </tbody>
            </table>
          </div>
          <p>
            <b>Nicht gespeichert werden:</b> Name, E-Mail-Adresse, exakte Adresse, IP-Adresse (dauerhaft), Seriennummern
            oder andere identifizierende Merkmale.
          </p>

          <h3>3.2 Anlagen-Kennung (Pseudonymisierung)</h3>
          <p>
            Für Aktualisierungen und Löschungen trägt jede Anlage eine Kennung aus 64 Zeichen. Seit eedc 4.3.5 erzeugt die
            App diese Kennung zufällig und speichert sie bei Ihrer Anlage; sie enthält keine Anlagendaten. Sendet eine
            ältere App-Version ohne Kennung, bildet der Server sie als SHA-256-Hash aus Leistung (kWp), Installationsjahr,
            Region und einem serverseitigen Geheimnis. In beiden Fällen lässt sich aus der Kennung <b>nicht</b> auf Ihre
            Anlage zurückschließen. Sendet dieselbe Anlage erneut mit einer anderen Kennung, erkennt der Server sie an
            übereinstimmenden Monatswerten wieder und führt den vorhandenen Eintrag weiter. Die Kennung dient
            ausschließlich dazu, Ihre Anlage wiederzuerkennen, wenn Sie Daten aktualisieren oder löschen möchten.
          </p>

          <h3>3.3 Was mit den Anlagendaten geschieht</h3>
          <p>
            Die Anlagendaten werden auf dieser Website ausgewertet und veröffentlicht: als Summen, Mediane, Durchschnitte
            und Verteilungen, jeweils mit der Zahl der Anlagen. <span className="schwelle">{datenschutzAuswertung(s)}</span>{' '}
            Name, Adresse und Kennung erscheinen nie; erkennbar sind Bundesland und Größenklasse.
          </p>
          <p>
            Für den Vergleich in eedc liefert der Server außerdem Ranglisten sowie Höchst- und Kleinstwerte einzelner
            Anlagen — mit Region und Leistung, ohne Namen und Adresse — und zu einer Kennung den Verlauf der zugehörigen
            Anlage.
          </p>
          <p>
            Dieselben Auswertungen stehen als offene Daten zum Herunterladen bereit (Lizenz CC BY 4.0), für die ganze
            Community, je Region und je Größenklasse. Wer eine solche Datei heruntergeladen hat, behält sie; eine spätere
            Löschung Ihrer Anlage wirkt auf dieser Website und in neuen Dateien, nicht in bereits heruntergeladenen.
          </p>

          <h3>3.4 Server-Logs und Lösch-Anfragen</h3>
          <p>
            Beim Zugriff auf diese Website werden IP-Adresse, Zeitpunkt und aufgerufene Seite vorübergehend in Server-Logs
            gespeichert und nach höchstens 7 Tagen gelöscht. Sie dienen ausschließlich dem Schutz vor Missbrauch und der
            Abwehr von Angriffen. Adressen, von denen Angriffe ausgingen, können darüber hinaus in einer Sperrliste
            stehen.
          </p>
          <p>
            Der Server zählt außerdem je Tag, wie viele Anfragen von eedc (Add-on oder eigenständige Installation, mit
            Version) und aus dem Browser kommen und wie viele Anlagen senden oder abgerufen werden — als Anzahl, ohne
            IP-Adresse. Welche Anlage an einem Tag dabei war, merkt sich der Server längstens bis zum Ende des Folgetags.
          </p>
          <p>
            Beim Löschen einer Anlage speichert der Server zusätzlich die IP-Adresse der Anfrage, um Lösch-Anfragen zu
            begrenzen (höchstens 30 je Stunde und Adresse). Diese Einträge werden nach spätestens einer Stunde
            gelöscht.
          </p>

          <h3>3.5 Abruf öffentlicher Wetterdaten</h3>
          <p>
            Der Server ruft einmal am Tag Gebietsmittel des Deutschen Wetterdienstes ab (Sonnenscheindauer und
            Lufttemperatur je Bundesland). Dabei werden keine Daten von Anlagen oder Besuchern übertragen. Ihr Browser
            nimmt beim Besuch dieser Website keine Verbindung zum Wetterdienst oder zu anderen fremden Servern auf;
            Schriften und Grafiken kommen von dieser Website.
          </p>
        </section>

        <section>
          <h2 className="pt">4. Rechtsgrundlage</h2>
          <p>
            Die Verarbeitung der Anlagendaten erfolgt auf Grundlage Ihrer <b>Einwilligung</b> (Art. 6 Abs. 1 lit. a
            DSGVO). Sie erteilen diese Einwilligung aktiv, wenn Sie in eedc unter «Einstellungen → Stammdaten →
            Community-Share» den Schalter «Teilen» einschalten. Die Verarbeitung der Server-Logs erfolgt auf Grundlage
            unseres <b>berechtigten Interesses</b> (Art. 6 Abs. 1 lit. f DSGVO) am sicheren Betrieb der Website.
          </p>
        </section>

        <section>
          <h2 className="pt">5. Zweck der Datenverarbeitung</h2>
          <ul className="cl">
            <li><span><b>Statistik:</b> öffentliche Auswertungen der geteilten Anlagen auf dieser Website und als offene Daten.</span></li>
            <li><span><b>Vergleich:</b> Vergleich der eigenen Anlage mit der Community in eedc.</span></li>
          </ul>
          <p>
            Über die Veröffentlichung dieser Auswertungen hinaus werden keine Daten an Dritte weitergegeben. Es gibt keine
            Nutzung für Werbung und keinen Verkauf von Daten.
          </p>
        </section>

        <section>
          <h2 className="pt">6. Speicherdauer</h2>
          <div className="tbx">
            <table className="tb">
              <thead><tr><th>Datenart</th><th>Speicherdauer</th></tr></thead>
              <tbody>
                <tr>
                  <td>Anlagendaten</td>
                  <td>Bis Sie diese löschen. Danach bleibt nur der Vermerk, dass es eine geteilte Anlage gab: Zeitpunkt des ersten Teilens und des Löschens, eedc-Version und Art der Installation — ohne Kennung, Region, Leistung oder Messwerte.</td>
                </tr>
                <tr><td>IP-Adresse bei Lösch-Anfragen</td><td>Höchstens eine Stunde</td></tr>
                <tr><td>Server-Logs</td><td>Höchstens 7 Tage</td></tr>
                <tr><td>Zählung der Zugriffe je Tag</td><td>Nur Anzahlen; welche Anlage dabei war, längstens bis zum Ende des Folgetags</td></tr>
              </tbody>
            </table>
          </div>
        </section>

        <section>
          <h2 className="pt">7. Ihre Rechte</h2>
          <p>Sie haben folgende Rechte bezüglich Ihrer Daten:</p>
          <ul className="cl">
            <li><span><b>Auskunft (Art. 15 DSGVO):</b> Sie können erfragen, welche Daten über Sie gespeichert sind.</span></li>
            <li><span><b>Löschung (Art. 17 DSGVO):</b> Sie können Ihre Daten jederzeit in eedc unter «Einstellungen → Stammdaten → Community-Share» mit der Schaltfläche «Geteilte Daten löschen» oder durch Kontakt löschen lassen.</span></li>
            <li><span><b>Widerruf (Art. 7 Abs. 3 DSGVO):</b> Sie können Ihre Einwilligung jederzeit widerrufen (durch Löschen der Daten).</span></li>
            <li><span><b>Beschwerde:</b> Sie haben das Recht, sich bei einer Aufsichtsbehörde zu beschweren.</span></li>
          </ul>
        </section>

        <section>
          <h2 className="pt">8. Cookies und Speicher im Browser</h2>
          <p>
            Diese Website verwendet keine Cookies und kein Tracking. Es werden keine Analyse-Werkzeuge und keine
            Social-Media-Plugins eingesetzt. Wenn Sie zwischen heller und dunkler Darstellung umschalten, merkt sich Ihr
            Browser diese Wahl auf Ihrem Gerät; sie wird nicht übertragen.
          </p>
        </section>

        <section>
          <h2 className="pt">9. Hosting</h2>
          <p>Diese Website wird auf eigener Infrastruktur des Betreibers gehostet. Die Server befinden sich in Deutschland.</p>
        </section>

        <section>
          <h2 className="pt">10. Datensicherheit</h2>
          <p>
            Die Übertragung erfolgt ausschließlich verschlüsselt über HTTPS (TLS 1.2/1.3). Die Datenbank ist durch
            Zugriffskontrollen geschützt und nur vom Betreiber erreichbar.
          </p>
        </section>

        <section>
          <h2 className="pt">11. Änderungen dieser Datenschutzerklärung</h2>
          <p>
            Diese Datenschutzerklärung kann bei Bedarf angepasst werden. Die aktuelle Version ist immer auf dieser Seite
            verfügbar.
          </p>
          <p className="fn">Stand: Dezember 2026</p>
        </section>
      </div>
    </Textseite>
  )
}
