// Marke «eedc Community» und Navigation wie im Mockup. Die Navigation zeigt nur Seiten, die es gibt (Schritt A3: Lage,
// Photovoltaik, Balkonkraftwerk); jede weitere kommt mit ihrem Schritt. Dazu der Umschalter hell und dunkel.
import { Link, NavLink, useLocation } from 'react-router-dom'

import type { Thema } from '../thema'

export const SEITEN = [
  { pfad: '/', name: 'Lage' },
  { pfad: '/photovoltaik', name: 'Photovoltaik' },
  { pfad: '/balkonkraftwerk', name: 'Balkonkraftwerk' },
]

export function Kopf({ thema, wechseln }: { thema: Thema; wechseln: () => void }) {
  const { search } = useLocation()
  return (
    <header className="top">
      <div className="wrap topin">
        <Link className="brand" to={{ pathname: '/', search }}>
          <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
            <circle cx="10" cy="10" r="8" className="marke-ring" />
            <circle cx="10" cy="10" r="3.5" className="marke-punkt" />
          </svg>
          eedc <span>Community</span>
        </Link>
        <nav className="nav" aria-label="Themen">
          {SEITEN.map((s) => (
            <NavLink key={s.pfad} to={{ pathname: s.pfad, search }} end className={({ isActive }) => (isActive ? 'on' : undefined)}>
              {s.name}
            </NavLink>
          ))}
        </nav>
        <button type="button" className="thema" onClick={wechseln} aria-pressed={thema === 'hell'}>
          {thema === 'hell' ? 'Dunkel' : 'Hell'}
        </button>
      </div>
    </header>
  )
}
