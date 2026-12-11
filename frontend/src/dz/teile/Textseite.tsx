// Rahmen der Textseiten «Daten und Methode», «Datenschutz» und «Impressum» (Schritt A7): ohne Filterzeile, Überschrift,
// Einleitung, Inhalt und Fuß. Die Seite bleibt lesbar, wenn die Route «Methode» nicht antwortet — die Sätze mit einer
// Schwelle stehen dann in der Fassung ohne Zahl (`wert.tsx`). Eine Sprungmarke in der Adresse (#mitmachen) führt nach
// dem Laden zur Stelle.
import { useEffect, type ReactNode } from 'react'
import { useLocation } from 'react-router-dom'

import type { Kopf } from '../typen'
import { MindestgruppeKontext } from '../wert'
import { Fuss } from './Fuss'
import { Statusleiste } from './Statusleiste'

interface Props {
  titel: string
  lead?: ReactNode
  /** Kopf aus der Route «Methode» — `null`, solange sie nicht (oder nie) geantwortet hat. */
  kopf: Kopf | null
  /** Statusleiste zeigen (nur «Daten und Methode»). */
  statusleiste?: boolean
  children: ReactNode
}

export function Textseite({ titel, lead, kopf, statusleiste = false, children }: Props) {
  const { hash } = useLocation()
  useEffect(() => {
    if (!hash) return
    document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView?.()
  }, [hash, kopf !== null])
  return (
    <MindestgruppeKontext.Provider value={kopf?.mindestgruppe ?? null}>
      {statusleiste && kopf ? <Statusleiste kopf={kopf} /> : null}
      <main className="wrap textseite">
        <div className="head">
          <div>
            <h1>{titel}</h1>
            {lead ? <p className="lead">{lead}</p> : null}
          </div>
        </div>
        {children}
        <Fuss />
      </main>
    </MindestgruppeKontext.Provider>
  )
}
