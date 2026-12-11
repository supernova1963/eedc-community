// Marke «eedc Community» und Navigation wie im Mockup. Die Navigation zeigt nur Seiten, die es gibt (Schritt A6: Lage,
// Photovoltaik, Balkonkraftwerk, Prognose & Wetter, Speicher, Wärmepumpe, E-Mobilität, Anlage wie meine); jede weitere
// kommt mit ihrem Schritt. Dazu der Umschalter hell und dunkel.
// Die Navigation bleibt eine Zeile; passt sie nicht, schiebt sie seitlich (dz.css), und der gewählte Eintrag steht beim
// Öffnen im sichtbaren Teil. Schmal (Telefon) stehen Marke und Umschalter in einer Zeile, die Navigation darunter.
import { useLayoutEffect, useRef } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'

import type { Thema } from '../thema'

export const SEITEN = [
  { pfad: '/', name: 'Lage' },
  { pfad: '/photovoltaik', name: 'Photovoltaik' },
  { pfad: '/balkonkraftwerk', name: 'Balkonkraftwerk' },
  { pfad: '/prognose-und-wetter', name: 'Prognose & Wetter' },
  { pfad: '/speicher', name: 'Speicher' },
  { pfad: '/waermepumpe', name: 'Wärmepumpe' },
  { pfad: '/e-mobilitaet', name: 'E-Mobilität' },
  { pfad: '/anlage-wie-meine', name: 'Anlage wie meine' },
]

export function Kopf({ thema, wechseln }: { thema: Thema; wechseln: () => void }) {
  const { search, pathname } = useLocation()
  const nav = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const n = nav.current
    const an = n?.querySelector<HTMLElement>('a.on')
    if (!n || !an) return
    if (an.offsetLeft < n.scrollLeft || an.offsetLeft + an.offsetWidth > n.scrollLeft + n.clientWidth) {
      n.scrollLeft = an.offsetLeft - (n.clientWidth - an.offsetWidth) / 2
    }
  }, [pathname])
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
        <nav className="nav" aria-label="Themen" ref={nav}>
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
