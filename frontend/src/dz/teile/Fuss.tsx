// Fuß der Seite. Der Satz ist ein Entwurf (Bau-Konzept §2 Regel 10); er kommt aus `wert.tsx` (`fussSatz`) und folgt der
// Mindestgruppe aus dem Kopf der Antwort — seit Schritt A5b: «Jede Zahl nennt, auf wie vielen Anlagen sie beruht —
// manchmal ist es eine einzige.» Darunter seit Schritt A7 die vier Verweise «Daten und Methode · Datenschutz · Impressum ·
// Mitmachen mit eedc» (der letzte führt auf den Abschnitt «Mitmachen» von «Daten und Methode»).
import { Link } from 'react-router-dom'

import { fussSatz, useMindestgruppe } from '../wert'

export const FUSS_VERWEISE: { name: string; ziel: string }[] = [
  { name: 'Daten und Methode', ziel: '/daten-und-methode' },
  { name: 'Datenschutz', ziel: '/datenschutz' },
  { name: 'Impressum', ziel: '/impressum' },
  { name: 'Mitmachen mit eedc', ziel: '/daten-und-methode#mitmachen' },
]

export function Fuss() {
  const m = useMindestgruppe()
  return (
    <footer className="footer">
      <p>
        {fussSatz(m)}
        eedc rechnet die Werte in der Anlage, der Server zählt und ordnet sie nur. Keine Namen, keine Adressen, kein
        Standort feiner als das Bundesland.
      </p>
      <nav aria-label="Rechtliches">
        {FUSS_VERWEISE.map((v) => <Link key={v.ziel} to={v.ziel}>{v.name}</Link>)}
      </nav>
    </footer>
  )
}
