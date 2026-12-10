// Fuß der Seite. Der Satz ist ein Entwurf (Bau-Konzept §2 Regel 10); er kommt aus `wert.tsx` (`fussSatz`) und folgt der
// Mindestgruppe aus dem Kopf der Antwort — seit Schritt A5b: «Jede Zahl nennt, auf wie vielen Anlagen sie beruht —
// manchmal ist es eine einzige.» Verweise auf «Daten und Methode», «Datenschutz», «Impressum», «Mitmachen» erscheinen erst
// mit Schritt A7.
import { fussSatz, useMindestgruppe } from '../wert'

export function Fuss() {
  const m = useMindestgruppe()
  return (
    <footer className="footer">
      <p>
        {fussSatz(m)}
        eedc rechnet die Werte in der Anlage, der Server zählt und ordnet sie nur. Keine Namen, keine Adressen, kein
        Standort feiner als das Bundesland.
      </p>
    </footer>
  )
}
