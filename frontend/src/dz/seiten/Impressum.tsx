// Seite «Impressum» der neuen Oberfläche (Schritt A7): wörtlich aus dem heutigen Impressum (frontend/src/pages/
// Impressum.tsx, unberührt), in der Gestaltung der neuen Seiten. Kein Abruf: der Inhalt hängt an keiner Antwort.
import { Textseite } from '../teile/Textseite'

export function Impressum() {
  return (
    <Textseite titel="Impressum" kopf={null}>
      <div className="p recht">
        <section>
          <h2 className="pt">Angaben gemäß § 5 TMG / § 5 DDG</h2>
          <p><b>Gernot Rau</b><br />Am Sträßchen 3<br />51588 Nümbrecht<br />Deutschland</p>
        </section>

        <section>
          <h2 className="pt">Kontakt</h2>
          <p>E-Mail: <a href="mailto:gernot.rau@icloud.com">gernot.rau@icloud.com</a></p>
        </section>

        <section>
          <h2 className="pt">Verantwortlich für den Inhalt gemäß § 18 Abs. 2 MStV</h2>
          <p><b>Gernot Rau</b><br />Am Sträßchen 3<br />51588 Nümbrecht</p>
        </section>

        <section>
          <h2 className="pt">Haftungsausschluss</h2>
          <h3>Haftung für Inhalte</h3>
          <p>
            Die Inhalte dieser Seite wurden mit größter Sorgfalt erstellt. Für die Richtigkeit, Vollständigkeit und
            Aktualität der Inhalte kann jedoch keine Gewähr übernommen werden. Als Diensteanbieter bin ich gemäß § 7 Abs. 1
            TMG für eigene Inhalte auf diesen Seiten nach den allgemeinen Gesetzen verantwortlich. Nach §§ 8 bis 10 TMG bin
            ich als Diensteanbieter jedoch nicht verpflichtet, übermittelte oder gespeicherte fremde Informationen zu
            überwachen oder nach Umständen zu forschen, die auf eine rechtswidrige Tätigkeit hinweisen.
          </p>
          <h3>Haftung für Links</h3>
          <p>
            Diese Seite enthält Links zu externen Webseiten Dritter, auf deren Inhalte ich keinen Einfluss habe. Deshalb
            kann ich für diese fremden Inhalte auch keine Gewähr übernehmen. Für die Inhalte der verlinkten Seiten ist stets
            der jeweilige Anbieter oder Betreiber der Seiten verantwortlich.
          </p>
        </section>

        <section>
          <h2 className="pt">Urheberrecht</h2>
          <p>
            Die durch den Seitenbetreiber erstellten Inhalte und Werke auf diesen Seiten unterliegen dem deutschen
            Urheberrecht. Die Software (EEDC) ist unter der MIT-Lizenz veröffentlicht und Open Source verfügbar auf{' '}
            <a href="https://github.com/supernova1963/eedc-homeassistant" rel="noopener noreferrer">GitHub</a>.
          </p>
        </section>

        <section>
          <h2 className="pt">Über dieses Projekt</h2>
          <p>
            EEDC Community ist Teil des EEDC-Projekts (Energie Effizienz Data Center) – einem Open-Source-Tool zur Analyse
            von PV-Anlagen. Die Community-Plattform ermöglicht den anonymen Vergleich von PV-Anlagendaten zur gegenseitigen
            Unterstützung und Optimierung. Das Projekt wird privat und ohne kommerzielle Absichten betrieben.
          </p>
        </section>
      </div>
    </Textseite>
  )
}
