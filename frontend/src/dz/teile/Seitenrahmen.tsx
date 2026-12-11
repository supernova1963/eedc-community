// Rahmen jeder Seite: Statusleiste, Überschrift mit gewählter Gruppe, Einleitung, Filterzeile, Satz zum Zeitraum,
// Hinweise (alter Verweis mit Kennung, unbekannter Filter, Fehler, lädt) und der Fuß. Der Inhalt kommt von der Seite.
import type { ReactNode } from 'react'

import type { Zustand } from '../api'
import type { Kopf, Zeitraum } from '../typen'
import { GruppennameKontext, MindestgruppeKontext } from '../wert'
import { Fuss } from './Fuss'
import { Statusleiste } from './Statusleiste'
import { ZeitraumSatz } from './Zeitraum'

interface Props<T extends { kopf: Kopf; filter: { zeitraum: Zeitraum } }> {
  titel: string
  /** Name der gewählten Gruppe hinter dem Titel («Bayern · über 10 bis 15 kWp»). */
  gruppe: string | null
  /** Name der gewählten Klasse, wenn sie zusammengelegt ist (für «zusammengelegt» an Werten). */
  gruppenname: string | null
  lead: ReactNode
  filterzeile: ReactNode
  zustand: Zustand<T>
  anlageInAdresse: boolean
  zuruecksetzen: () => void
  nochmal: () => void
  children: (a: T) => ReactNode
  /** Angaben der Seite in der Statusleiste (Schritt A6: Stand des Wetterdienstes). */
  status?: (a: T) => ReactNode
}

export function Seitenrahmen<T extends { kopf: Kopf; filter: { zeitraum: Zeitraum } }>(p: Props<T>) {
  const { zustand } = p
  const a = zustand.art === 'antwort' || zustand.art === 'laedt' ? zustand.daten : null
  return (
    <MindestgruppeKontext.Provider value={a?.kopf.mindestgruppe ?? null}>
      <GruppennameKontext.Provider value={p.gruppenname}>
        {a ? <Statusleiste kopf={a.kopf} zusatz={p.status?.(a)} /> : null}
        <main className="wrap" aria-busy={zustand.art === 'laedt'}>
          <div className="head">
            <div>
              <h1>{p.titel}{p.gruppe ? <span className="gruppe"> · {p.gruppe}</span> : null}</h1>
              <p className="lead">{p.lead}</p>
              {a ? <ZeitraumSatz zr={a.filter.zeitraum} /> : null}
            </div>
            {p.filterzeile}
          </div>
          {p.anlageInAdresse ? <p className="note hinweis-anlage">Die eigene Anlage zeigt eedc in der App.</p> : null}
          {zustand.art === 'unbekannter_filter' ? (
            <div className="note fehler" role="alert">
              <p>{zustand.satz}</p>
              <button type="button" className="btn" onClick={p.zuruecksetzen}>Filter zurücksetzen</button>
            </div>
          ) : null}
          {zustand.art === 'fehler' ? (
            <div className="note fehler" role="alert">
              <p>Die Zahlen konnten nicht geladen werden. {zustand.satz}</p>
              <button type="button" className="btn" onClick={p.nochmal}>Erneut versuchen</button>
            </div>
          ) : null}
          {zustand.art === 'laedt' && !a ? <p className="laedt" role="status">Die Zahlen werden geladen …</p> : null}
          {a ? p.children(a) : null}
          <Fuss />
        </main>
      </GruppennameKontext.Provider>
    </MindestgruppeKontext.Provider>
  )
}
