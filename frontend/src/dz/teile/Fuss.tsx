// Fuß der Seite. Der Satz ist ein Entwurf (Bau-Konzept §2 Regel 10); die Mindestgruppe kommt aus dem Kopf der Antwort.
// Verweise auf «Daten und Methode», «Datenschutz», «Impressum», «Mitmachen» erscheinen erst mit Schritt A7.
import { useMindestgruppe } from '../wert'

export function Fuss() {
  const m = useMindestgruppe()
  return (
    <footer className="footer">
      <p>
        {m !== null ? `Jede gezeigte Zahl beruht auf mindestens ${m} Anlagen. ` : ''}
        eedc rechnet die Werte in der Anlage, der Server zählt und ordnet sie nur. Keine Namen, keine Adressen, kein
        Standort feiner als das Bundesland.
      </p>
    </footer>
  )
}
